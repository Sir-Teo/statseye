import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from statseye import Fact, Ledger, nba
from statseye.cli import main
from statseye.core import canonical, stamp
from statseye.learn import _fit, evaluate, samples, train
from statseye.nba_features import frames, inputs
from statseye.predict import compare, distribution, forecast, tails

SOURCE = "test-hoops"
END = datetime(2026, 7, 1, tzinfo=UTC)
LEAD = timedelta(minutes=30)


def season(n):
    for i in range(16):
        tip = datetime(n, 1, 1, tzinfo=UTC) + timedelta(days=i)
        base = dict(
            scope=nba.scope(n), event_id=str(i), source=SOURCE, effective_at=tip, revision=1
        )
        yield Fact(
            **base,
            kind="schedule",
            received_at=tip - timedelta(days=2),
            value={"participants": ["a", "b"], "starts_at": stamp(tip), "status": "scheduled"},
        )
        if i > 1:
            yield Fact(
                **base,
                kind="availability",
                received_at=tip - LEAD,
                value={
                    "players": {
                        "a1": {"team_id": "a", "status": "Questionable"},
                        "a99": {"team_id": "a", "status": "Out"},
                    }
                },
            )
        # Candidate IDs change as players sit. Do not give the feature builder this roster.
        players = {}
        for team in "ab":
            for p in range(8):
                if p == i % 8:
                    continue
                players[team + str(p)] = {
                    "team_id": team,
                    "pts": 10 + p,
                    "min": 24 + p,
                    "reb": p,
                    "ast": 1 + i % 3,
                    "fg3m": p % 3,
                    "fga": 10,
                    "fg3a": 4,
                    "fta": 3,
                }
        delta = (-1) ** i * (i + 2)
        yield Fact(
            **base,
            kind="result",
            received_at=tip + timedelta(hours=3),
            value={
                "players": players,
                "teams": {
                    "a": {"pts": 102 + delta, "plus_minus": delta},
                    "b": {"pts": 102, "plus_minus": -delta},
                },
            },
        )
        yield Fact(
            **base,
            kind="price_archive",
            subject="odds_api_consensus",
            received_at=tip + timedelta(hours=3),
            value={"close_spread": -4},
        )


@pytest.fixture
def archive(ledger):
    for n in (2024, 2025, 2026):
        ledger.append(season(n))
    return ledger


def features(db, **kw):
    params = dict(first=2024, year=2026, until=END, leads=[LEAD], source=SOURCE, emit_from=2026)
    return list(frames(db, **(params | kw)))


def data(db):
    params = dict(lead=30, watermark=db.watermark, mode="recorded", source=SOURCE)
    blocks = list(samples(db, first=2024, last=2026, **params))
    return train(blocks[:-1], **params), blocks


def test_features_only_use_visible_prior_players(archive):
    rows = features(archive)
    assert len(rows) == 16
    first = rows[0]
    assert first["teams"]["a"]["roles"] == {}
    assert first["report_at"] is None
    assert first["previous_price_rating"] > 2
    game, roles = inputs(rows[1])
    assert "a0" not in roles and "a1" in roles
    assert roles["a1"]["games"] == 1
    assert roles["a1"]["career_window"] == 29
    assert game["lost_minutes"] == 0
    later = rows[-1]
    a = later["teams"]["a"]
    assert len(a["games"]) == 10 and a["games"][-1] == "14"
    assert a["listed_without_role"] == ["a99"]
    assert a["roles"]["a1"]["appearances"] == 9
    assert a["roles"]["a1"]["min_10"] == 25
    assert a["roles"]["a1"]["role_min"] == 22.5
    assert inputs(later)[0]["lost_minutes"] == 11.25
    assert inputs(later)[1]["a1"]["other_minutes"] == 0
    assert inputs(later)[1]["a2"]["other_minutes"] == 11.25
    assert inputs(later)[1]["b2"]["other_minutes"] == 0
    assert later["report_age_minutes"] == 0
    assert later == features(archive, event_id="15", since=END - timedelta(days=170))[0]


def test_late_revision_cannot_rewrite_old_decisions(archive):
    old = features(archive)
    event = next(f for f in season(2026) if f.kind == "result")
    revised = event.to_dict()
    revised["value"]["teams"]["a"]["plus_minus"] = 99
    revised.update(received_at="2026-01-12T23:30:00Z", revision=2)
    archive.append([Fact.from_dict(revised)])
    fresh = features(archive)
    assert all(old[i]["feature_id"] == fresh[i]["feature_id"] for i in range(12))
    assert old[12]["rating"] != fresh[12]["rating"]
    assert old == features(archive, watermark=3)
    assert fresh[12]["state_id"] != old[12]["state_id"]


def test_training_and_forecast(archive):
    model, blocks = data(archive)
    row = features(archive)[-1]
    before = canonical(row)
    result = compare(model, row, "a1", chance=0.25, prop=("a1", "pts", 11))
    assert canonical(row) == before
    assert result["baseline"] == forecast(model, row, prop=("a1", "pts", 11))
    assert result["out"]["players"]["a1"]["play"] == 0
    assert result["out"]["players"]["a1"]["expected"]["min"] == 0
    assert result["out"]["prop"]["if_playing"] is None
    assert result["plays"]["players"]["a1"]["play"] == 1
    assert sum(result["plays"]["prop"]["if_playing"].values()) == pytest.approx(1)
    assert result["mixture"]["players"]["a1"]["min"] == pytest.approx(
        0.25 * result["plays"]["players"]["a1"]["expected"]["min"]
    )
    for name in ("baseline", "plays", "out"):
        pred = result[name]
        for rotation in pred["rotation"].values():
            assert sum(rotation["minutes"].values()) + rotation["unassigned"] == pytest.approx(240)
            for p, m in rotation["minutes"].items():
                assert 0 <= m <= 48 * pred["players"][p]["play"] + 1e-9
    assert forecast(model, features(archive)[0])["rotation"]["a"]["unassigned"] == 240
    metrics = evaluate(model, blocks[-1])
    assert metrics["games"] == 16
    assert metrics["covered_appearances"] < metrics["total_appearances"]
    assert 0 <= metrics["appearance_brier"] <= 1
    assert set(metrics["game_models"]) == {"sports", "prior_prices", "results"}
    assert all(m["log_loss"] > 0 for m in metrics["game_models"].values())
    # Batch evaluation must agree with the portable runtime on every held-out game.
    actual = np.array([i % 2 == 0 for i in range(16)])
    for name, m in metrics["game_models"].items():
        preds = np.array([forecast(model, r)["games"][name]["home_win"] for r in features(archive)])
        assert m["brier"] == pytest.approx(np.mean((actual - preds) ** 2))
    assert archive.watermark == 3


def test_invalid_forecast_and_training(archive):
    model, blocks = data(archive)
    row = features(archive)[-1]
    for bad in [
        {"lead_seconds": 3},
        {"source": "other"},
        {"season": "2025"},
        {"cutoff": model["trained_through"]},
        {"first_season": 2025},
    ]:
        with pytest.raises(ValueError):
            forecast(model, row | bad)
    for bad in [{"a1": "Unknown"}, {"future": "Out"}]:
        with pytest.raises(ValueError):
            forecast(model, row, overrides=bad)
    with pytest.raises(ValueError):
        forecast(model | {"first": 2026}, row)
    with pytest.raises(ValueError):
        compare(model, row, "a1", chance=2)
    with pytest.raises(ValueError):
        forecast(model, row, prop=("a1", "pts", float("nan")))
    with pytest.raises(ValueError):
        distribution(model, "x", 1)
    with pytest.raises(ValueError):
        tails([1], -1)
    assert tails([0.1, 0.3, 0.6], 1) == {"under": 0.1, "push": 0.3, "over": 0.6}
    assert tails([0.1, 0.3, 0.6], 1.5) == {"under": 0.4, "push": 0, "over": 0.6}
    with pytest.raises(ValueError):
        evaluate(model, blocks[0])
    with pytest.raises(ValueError):
        train([blocks[0], blocks[2]], lead=30, watermark=3)
    with pytest.raises(ValueError):
        _fit(np.zeros((1, 1)), np.array([0]), ["k"], 1, binary=True)
    with pytest.raises(ValueError):
        _fit(np.zeros((0, 1)), np.array([]), ["k"], 1, binary=True)
    with pytest.raises(ValueError):
        features(archive, first=2027)
    with pytest.raises(ValueError):
        features(archive, first=2026, until=END - timedelta(days=370))
    with pytest.raises(ValueError):
        features(archive, first=2023)
    with pytest.raises(ValueError):
        list(samples(archive, first=2026, last=2026, lead=30, watermark=3))


def test_missing_and_delayed_labels(ledger):
    ledger.append(f for f in season(2026) if f.event_id != "0" or f.kind != "result")
    with pytest.raises(ValueError, match="missing label"):
        list(
            samples(
                ledger, first=2026, last=2026, lead=30, watermark=1, source=SOURCE, mode="recorded"
            )
        )


def test_forecast_cli(tmp_path, capsys):
    path = tmp_path / "league.sqlite"
    model = tmp_path / "model.json"
    with Ledger(path) as db:
        for n in [2024, 2025, 2026]:
            db.append(season(n))

    def run(action, *rest):
        return main(["--db", str(path), action, "2026", "--source", SOURCE, *rest])

    first = ["--first", "2024"]
    window = ["--until", stamp(END), "--event", "15"]
    assert run("nba-features", *first, *window) == 0
    row = json.loads(capsys.readouterr().out)
    assert run("nba-backtest", *first, "--test-from", "2026") == 0
    metrics = json.loads(capsys.readouterr().out)
    assert run("nba-train", *first, "--output", str(model)) == 0
    args = ["--model", str(model), *window]
    assert run("nba-predict", *args, "--compare", "a1", "--prop", "a1", "pts", "14.5") == 0
    branches = json.loads(capsys.readouterr().out)
    assert branches["baseline"]["model_id"] == metrics["model_id"]
    assert branches["baseline"]["feature_id"] == row["feature_id"]
    assert run("nba-predict", *args, "--out", "a1") == 0
    assert json.loads(capsys.readouterr().out)["players"] == branches["out"]["players"]
    assert run("nba-predict", *args, "--out", "a1", "--plays", "a1") == 1
    assert run("nba-predict", *args, "--chance", "0.1") == 1
    assert run("nba-predict", "--model", str(model), "--until", stamp(END), "--out", "a1") == 1
    assert run("nba-backtest", *first, "--test-from", "2024") == 1
    assert run("nba-features", *first, *window, "--event", "nope") == 1


def test_distribution_and_forced_exceptions(archive):
    model, _ = data(archive)
    row = features(archive)[-1]
    assert forecast(model, row) == forecast(
        json.loads(canonical(model)), json.loads(canonical(row))
    )
    for stat, bins in model["distributions"].items():
        for x in [-0.1, 1.5, 500]:
            assert sum(distribution(model, stat, x)) == pytest.approx(1)
        pmf = distribution(model, stat, -0.1)
        pmf[0] = 1000
        assert bins[0][1][0] <= 1
    hist = {"distributions": {"pts": [[0, [1, 0]], [1, [0, 1]]]}}
    assert distribution(hist, "pts", 0.25) == [0.75, 0.25]
    forced = compare(model, row, "a1", chance=0.2, prop=("a1", "pts", 10.5))
    outcome = forced["mixture"]["prop"]
    assert outcome["no_appearance"] == pytest.approx(0.8)
    assert sum(outcome["joint_with_playing"].values()) == pytest.approx(0.2)
    assert 0 < model["reported_out_play_rate"] < 0.01
    modified = next(
        f for f in season(2026) if f.event_id == "15" and f.kind == "availability"
    ).to_dict()
    modified["value"]["players"]["a1"]["status"] = "Out"
    modified["revision"] = 2
    archive.append([Fact.from_dict(modified)])
    new = features(archive)[-1]
    assert forecast(model, new)["players"]["a1"]["play"] == model["reported_out_play_rate"]
    assert forecast(model, new, overrides={"a1": "Out"})["players"]["a1"]["play"] == 0
    with pytest.raises(ValueError, match="training cutoff"):
        forecast(model, features(archive, first=2025)[-1])


def test_current_quote_is_only_a_comparator(archive):
    model, _ = data(archive)
    old = forecast(model, features(archive)[-1])
    tip = datetime(2026, 1, 16, tzinfo=UTC)
    archive.append(
        [
            Fact(
                scope=nba.scope(2026),
                event_id="15",
                source="operator",
                subject="pts:a1",
                revision=1,
                kind="price_quote",
                published_at=tip - 2 * LEAD,
                received_at=tip - LEAD,
                value={
                    "market": "player_total",
                    "player_id": "a1",
                    "stat": "pts",
                    "line": 10.5,
                    "odds": {"over": 1.9, "under": 1.9},
                    "expires_at": stamp(tip),
                },
            )
        ]
    )
    row = features(archive)[-1]
    new = forecast(model, row)
    assert new["games"] == old["games"]
    assert new["players"] == old["players"]
    assert new["observed_markets"][0]["probabilities"]["over"] == 0.5
    assert (
        forecast(model, row, overrides={"a1": "Out"})["observed_markets"] == new["observed_markets"]
    )
    assert new["feature_id"] != old["feature_id"]


def test_season_size_uses_only_pinned_archive_metadata(ledger):
    def rows(n):
        return (Fact.from_dict(f.to_dict() | {"source": nba.SOURCE}) for f in season(n))

    ledger.append(rows(2026), provenance=dict(adapter=nba.SOURCE, season=2026, expected_games=16))
    ledger.append(rows(2027), provenance=dict(adapter=nba.SOURCE, season=2026, expected_games=17))

    def frozen(watermark):
        return list(
            samples(ledger, first=2026, last=2026, lead=30, watermark=watermark, mode="recorded")
        )

    assert frozen(1)[0].matrices()[0].shape[0] == 16
    with pytest.raises(ValueError, match="conflicting"):
        frozen(None)
