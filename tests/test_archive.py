"""Opt-in offline integration against all five hash-pinned seasons."""

import os
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from statseye import Ledger, timeline
from statseye.core import instant
from statseye.nba import SOURCE, form_rows, import_season, scope

ROOT = os.environ.get("STATSEYE_NBA_CACHE")


@pytest.mark.skipif(not ROOT, reason="set STATSEYE_NBA_CACHE to the 25 pinned Parquet files")
@pytest.mark.parametrize("year", range(2022, 2027))
def test_archive(tmp_path, year):
    # Independent SQL over raw files. Never use the ledger to construct expected features.
    folder = Path(ROOT)
    with duckdb.connect(config={"threads": 1}) as raw:
        raw.read_parquet(str(folder / f"schedule-{year}.parquet")).create_view("schedule")
        raw.read_parquet(str(folder / f"injury_report-{year}.parquet")).create_view("injury")
        raw.read_parquet(str(folder / f"team_game_logs-{year}.parquet")).create_view("box")
        reports = raw.sql("""
            SELECT game_id, lead_m, epoch_us(max(report_time)) AS reported
            FROM schedule CROSS JOIN (VALUES (1440),(30),(5)) h(lead_m)
            LEFT JOIN injury USING(game_id)
            WHERE game_id LIKE '002%' AND report_time<=start_time-lead_m*INTERVAL '1 minute'
            GROUP BY game_id,lead_m
        """).fetchall()
        expected = {(game, lead): version for game, lead, version in reports}
        raw_rows = raw.sql("""
            SELECT game_id,team_id,plus_minus,epoch_us(start_time) FROM schedule JOIN box USING(game_id)
            WHERE game_id LIKE '002%' ORDER BY start_time,game_id
        """).fetchall()
    games = defaultdict(list)
    starts = {}
    for game, team, margin, us in raw_rows:
        start = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=us)
        starts[game] = start
        games[team].append((start, game, margin))
    assert len(starts) == 1230
    leads = [1440, 30, 5]
    end = datetime(year, 7, 1, tzinfo=UTC)
    with Ledger(tmp_path / "ledger.sqlite") as db:
        receipt = import_season(db, folder, year)
        assert receipt.duplicates == 0
        assert db.verify() == receipt.inserted
        assert not list(db.view(scope(year)).changes(end))
        if year == 2026:
            again = import_season(db, folder, year)
            assert again.inserted == 0 and again.duplicates == receipt.inserted
        view = db.view(scope(year), mode="historical")
        forecasts = form_rows(
            timeline(view, source=SOURCE, until=end, leads=[timedelta(minutes=n) for n in leads])
        )
        seen = set()
        counts = Counter()
        prev = None
        for row in forecasts:
            game = row["event_id"]
            at = instant(row["cutoff"])
            assert prev is None or prev <= at
            prev = at
            lead = row["lead_seconds"] // 60
            assert at == starts[game] - timedelta(minutes=lead)
            assert (game, lead) not in seen
            seen.add((game, lead))
            values = {f["kind"]: f for f in row["facts"]}
            assert set(values) <= {"schedule", "availability"}
            assert values["schedule"]["value"]["status"] == "scheduled"
            assert values.get("availability", {}).get("revision") == expected.get((game, lead))
            if "availability" in values:
                counts[lead] += 1
            for team, data in row["form"].items():
                prior = [(g, m) for t, g, m in games[team] if t + timedelta(hours=12) <= at][-10:]
                assert data["last_games"] == [g for g, _ in prior]
                assert data["mean_margin"] == (
                    sum(m for _, m in prior) / len(prior) if prior else None
                )
        assert seen == {(g, lead) for g in starts for lead in leads}
        print(year, receipt.inserted, len(seen), dict(counts))


@pytest.mark.skipif(not ROOT, reason="set STATSEYE_NBA_CACHE to the 25 pinned Parquet files")
def test_historical_forecasts_and_what_if(tmp_path):
    from statseye.learn import evaluate, samples, train
    from statseye.nba_features import frames
    from statseye.predict import compare

    with Ledger(tmp_path / "model.sqlite") as db:
        for year in range(2022, 2027):
            import_season(db, Path(ROOT), year)
        blocks = list(samples(db, first=2022, last=2026, lead=30, watermark=db.watermark))
        model = train(blocks[:-1], lead=30, watermark=db.watermark)
        metrics = evaluate(model, blocks[-1])
        assert metrics["games"] == 1230 and metrics["reports"] == 1208
        assert metrics["covered_appearances"] == 25775
        assert metrics["total_appearances"] == 26649
        assert metrics["game_models"]["prior_prices"]["log_loss"] == pytest.approx(
            0.582962, abs=1e-5
        )
        assert metrics["conditional_on_playing"]["pts"]["mae"] == pytest.approx(4.511167, abs=1e-5)
        [row] = frames(
            db,
            first=2022,
            year=2026,
            emit_from=2026,
            event_id="0022500260",
            until=datetime(2025, 11, 20, 0, 30, tzinfo=UTC),
            mode="historical",
            leads=[timedelta(minutes=30)],
        )
        test = compare(model, row, "203999", chance=0.5, prop=("203999", "pts", 29.5))
        assert test["out"]["prop"]["no_appearance"] == 1
        assert test["out"]["players"]["203999"]["expected"]["min"] == 0
        assert test["mixture"]["home_win"]["prior_prices"] == pytest.approx(0.19685947, abs=1e-5)
        assert db.watermark == 5
