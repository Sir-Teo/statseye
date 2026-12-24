import hashlib
import io
from datetime import timedelta

import duckdb
import pytest
from conftest import MIN, T, fact

from statseye import nba, timeline
from statseye.core import stamp


def sample():
    tip = int((T - nba.EPOCH) // timedelta(microseconds=1))

    def box(team, opp, score, delta):
        return {
            **dict.fromkeys(nba.STATS, 0),
            "team_id": team,
            "opp_team_id": opp,
            "min": 48,
            "pts": score,
            "fgm": score // 2,
            "fga": 70,
            "plus_minus": delta,
        }

    teams = [box("a", "b", 110, 10), box("b", "a", 100, -10)]
    players = []
    for t in teams:
        for i in range(5):
            players.append(
                {
                    **t,
                    "player_id": t["team_id"] + str(i),
                    "pts": t["pts"] // 5,
                    "fgm": t["fgm"] // 5,
                    "fga": 14,
                }
            )

    def report(mins, team):
        return {
            "team_id": team,
            "player_id": team + "1",
            "published": tip - mins * 60_000_000,
            "status": "Questionable",
            "reason": "Rest",
            "detail": None,
        }

    return {
        "schedule": [
            {
                "home_team_id": "a",
                "away_team_id": "b",
                "tip": tip,
                "neutral_site": False,
                "status": "final",
                "status_text": "secret",
            }
        ],
        "team_game_logs": teams,
        "player_game_logs": players,
        "injury_report": [report(61, "a"), report(30, "b")],
        "betting_lines": [
            {
                "provider_id": "test",
                "home_team_id": "a",
                "away_team_id": "b",
                "close_spread": 1.5,
                "open_total": 220,
                "internal": "postgame",
            }
        ],
    }


def test_archive_visibility_and_full_report_replacement(ledger):
    ledger.append(nba._game(2026, "g", sample()))
    default = ledger.view(nba.scope(2026))
    v = ledger.view(nba.scope(2026), mode="historical")
    late = T + timedelta(hours=12)
    assert not list(default.at(late))
    assert not list(v.at(T - timedelta(hours=49)))
    early = list(v.at(T - 60 * MIN, kind="availability"))[0]
    assert set(early.data["players"]) == {"a1"}
    facts = {f.kind: f for f in v.at(T - 30 * MIN)}
    assert set(facts) == {"schedule", "availability"}
    assert facts["schedule"].data == {
        "participants": ["a", "b"],
        "starts_at": stamp(T),
        "status": "scheduled",
        "neutral": False,
    }
    assert set(facts["availability"].data["players"]) == {"b1"}
    assert len(list(v.at(late - MIN))) == 2
    assert len(list(v.at(late))) == 4
    assert list(v.at(late, kind="price_archive"))[0].data == {
        "close_spread": 1.5,
        "open_total": 220,
    }
    assert len(list(v.at(late, kind="result"))[0].data["players"]) == 10


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda rows: rows["schedule"].clear(),
        lambda rows: rows["team_game_logs"][1].update(team_id="a"),
        lambda rows: rows["team_game_logs"].pop(),
        lambda rows: rows["team_game_logs"][0].update(plus_minus=-1),
        lambda rows: rows["player_game_logs"][0].update(pts=100),
        lambda rows: rows["player_game_logs"][1].update(player_id="a0"),
        lambda rows: rows["player_game_logs"][0].update(min=44),
        lambda rows: rows["player_game_logs"].pop(),
        lambda rows: rows["injury_report"][0].update(team_id="x"),
        lambda rows: rows["injury_report"][0].update(published=rows["schedule"][0]["tip"]),
        lambda rows: rows["betting_lines"][0].update(home_team_id="b"),
    ],
)
def test_corrupt_archive_atomic(ledger, corrupt):
    rows = sample()
    corrupt(rows)
    with pytest.raises(ValueError):
        ledger.append(nba._game(2026, "g", rows))
    assert ledger.verify() == ledger.watermark == 0


def test_pinned_download(tmp_path, monkeypatch):
    payload = b"fixture"
    h = hashlib.sha256(payload).hexdigest()
    (tmp_path / "nba.sha256").write_text(
        "".join(f"{h}  {name}-2026.parquet\n" for name in nba.TABLES)
    )
    monkeypatch.setattr(nba, "files", lambda package: tmp_path)
    monkeypatch.setattr(nba, "urlopen", lambda *a, **kw: io.BytesIO(payload))
    with pytest.raises(ValueError, match="missing"):
        nba.archive_files(tmp_path, 2026)
    files = nba.archive_files(tmp_path, 2026, download=True)
    assert set(files) == set(nba.TABLES)
    bad = tmp_path / files["schedule"]["name"]
    bad.write_bytes(b"different")
    with pytest.raises(ValueError, match="checksum"):
        nba.archive_files(tmp_path, 2026, download=True)
    assert bad.read_bytes() == b"different"
    monkeypatch.setattr(nba, "urlopen", lambda *a, **kw: io.BytesIO(b"changed upstream"))
    with pytest.raises(ValueError, match="upstream"):
        nba.archive_files(tmp_path / "other", 2026, download=True)
    # Published again and looked over: taken beside the first, and told by its own hash.
    new = hashlib.sha256(b"changed upstream").hexdigest()
    (tmp_path / "nba-reissued.sha256").write_text(f"{new}  schedule-2026.parquet\n")
    bad.write_bytes(payload)
    assert nba.archive_files(tmp_path, 2026)["schedule"]["sha256"] == h
    bad.write_bytes(b"changed upstream")
    assert nba.archive_files(tmp_path, 2026)["schedule"]["sha256"] == new


def test_form_uses_only_available_results_with_corrections(ledger):
    def row(game, minute, **extras):
        return fact(minute, event_id=game, scope=nba.scope(2026), source=nba.SOURCE, **extras)

    def fixture(g, tip):
        return row(
            g,
            0,
            kind="schedule",
            value={
                "status": "scheduled",
                "participants": ["a", "b"],
                "starts_at": stamp(T + tip * MIN),
            },
        )

    def result(g, at, margin, revision=1):
        return row(
            g,
            at,
            kind="result",
            revision=revision,
            effective_at=T,
            value={"teams": {"a": {"plus_minus": margin}, "b": {"plus_minus": -margin}}},
        )

    ledger.append(
        [
            fixture("f", 60),
            fixture("next", 110),
            result("prev", 30, 10),
            result("prev", 40, -2, 2),
            row("prev", 90, kind="result", withdrawn=True, value=None, revision=3),
        ]
    )

    def replay(since=None):
        return list(
            nba.form_rows(
                timeline(
                    ledger.view(nba.scope(2026)),
                    until=T + 120 * MIN,
                    since=since,
                    source=nba.SOURCE,
                    leads=[30 * MIN, 10 * MIN],
                )
            )
        )

    rows = replay()
    assert [r["form"]["a"]["mean_margin"] for r in rows] == [10, -2, -2, None]
    assert rows[0]["form"]["a"]["coverage"] == "unknown"
    assert replay(T + 40 * MIN) == rows[1:]
    with pytest.raises(ValueError):
        list(nba.form_rows(iter(()), 0))


def test_parquet_pipeline_rejects_partial_season(tmp_path, ledger):
    # Exercise all five real readers and the merge without networking.
    fixture = sample()
    with duckdb.connect() as db:
        for name, rows in fixture.items():
            for r in rows:
                r.update(season=2026, game_id="0022500001")
                if name == "schedule":
                    r["start_time"] = T
                if name == "injury_report":
                    r.update(
                        game_date=T.date(),
                        report_time=nba.EPOCH + timedelta(microseconds=r.pop("published")),
                    )
            fields = list(rows[0])
            parts = " UNION ALL ".join(
                "select " + ",".join(f'? as "{col}"' for col in fields) for _ in rows
            )
            vals = [r[col] for r in rows for col in fields]
            db.sql(parts, params=vals).write_parquet(str(tmp_path / f"{name}-2026.parquet"))
        with pytest.raises(ValueError, match="1230"):
            ledger.append(nba._season(db, tmp_path, 2026))
        assert list(nba._season(db, tmp_path, 2026, expected_games=1))
        with pytest.raises(ValueError, match="positive"):
            list(nba._season(db, tmp_path, 2026, expected_games=0))
    assert ledger.watermark == 0


def test_partial_archive_time_fence_and_missing_boxes(ledger):
    data = sample()
    data["player_game_logs"] = []
    data["team_game_logs"] = []

    def kinds(at):
        return [f.kind for f in nba._game(2026, "g", data, at)]

    assert kinds(T - timedelta(days=3)) == []
    assert kinds(T - timedelta(days=2)) == ["schedule"]
    assert kinds(T - 31 * MIN) == ["schedule", "availability"]
    assert kinds(T) == ["schedule", "availability", "availability"]
    with pytest.raises(ValueError, match="incomplete"):
        ledger.append(nba._game(2026, "g", data, T + timedelta(hours=12)))
    assert ledger.watermark == 0


def test_partial_import_requires_verified_local_files(tmp_path, ledger):
    manifest = tmp_path / "inputs.sha256"
    lines = []
    for table in nba.TABLES:
        payload = table.encode()
        filename = f"{table}-2026.parquet"
        (tmp_path / filename).write_bytes(payload)
        lines.append(hashlib.sha256(payload).hexdigest() + "  " + filename)
    manifest.write_text("\n".join(lines))
    assert len(nba.archive_files(tmp_path, 2026, manifest=manifest)) == 5
    with pytest.raises(ValueError, match="both"):
        nba.import_season(ledger, tmp_path, 2026, manifest=manifest)
    with pytest.raises(ValueError, match="outside"):
        nba.import_season(
            ledger, tmp_path, 2026, manifest=manifest, partial_through=T - timedelta(days=400)
        )
    with pytest.raises(ValueError, match="local"):
        nba.import_season(
            ledger, tmp_path, 2026, manifest=manifest, partial_through=T, download=True
        )
    manifest.write_text("\n".join(lines * 2))
    with pytest.raises(ValueError, match="duplicate manifest"):
        nba.archive_files(tmp_path, 2026, manifest=manifest)
