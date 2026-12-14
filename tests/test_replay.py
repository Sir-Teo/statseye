import json

import pytest
from conftest import MIN, S, T, fact, schedule

from statseye import Deadline, Fact, Ledger, Scope, timeline
from statseye.cli import main


def decisions(ledger, events, **overrides):
    ledger.append(events)
    params = dict(source="official", until=T + 200 * MIN, leads=[10 * MIN, 30 * MIN])
    return [r for r in timeline(ledger.view(S), **(params | overrides)) if isinstance(r, Deadline)]


def test_schedule_revision_at_deadline(ledger):
    issued = decisions(ledger, [schedule(), schedule(start=120, at=30, revision=2), fact(90)])
    assert [r.snapshot.cutoff for r in issued] == [T + 90 * MIN, T + 110 * MIN]
    assert fact(90) in issued[0].snapshot.facts
    assert all(r.schedule_revision == 2 for r in issued)


@pytest.mark.parametrize(
    "cancel",
    [
        fact(30, revision=2, kind="schedule", value={"status": "cancelled"}),
        fact(30, revision=2, kind="schedule", value={"status": "started"}),
        fact(30, revision=2, kind="schedule", value={"status": "postponed"}),
        fact(30, revision=2, kind="schedule", withdrawn=True, value=None),
        fact(30, kind="result", value={"winner": "b"}),
    ],
)
def test_cancellations_and_early_results(ledger, cancel):
    assert decisions(ledger, [schedule(), cancel]) == []


def test_late_and_reissued(ledger):
    out = decisions(ledger, [schedule(at=40), schedule(start=130, at=55, revision=2)])
    assert [(r.schedule_revision, r.lead // MIN) for r in out] == [(1, 10), (2, 30), (2, 10)]


def test_pregame_no_leakage_and_independent_source(ledger):
    early = [schedule(), fact(1), schedule(start=100, source="untrusted")]
    first = decisions(ledger, early)
    later = [fact(51, revision=2, effective_at=T), fact(80, kind="result", value={"winner": "a"})]
    second = decisions(ledger, later)
    assert [r.snapshot.to_dict()["snapshot_id"] for r in first] == [
        r.snapshot.to_dict()["snapshot_id"] for r in second
    ]
    assert all(f.kind != "result" for r in second for f in r.snapshot.facts)
    assert len(first) == 2


def test_scope_independent_athletics(ledger):
    s = Scope("athletics", "diamond-league", "2025")
    race = schedule(event_id="100m", scope=s)
    payload = race.to_dict()
    payload["value"]["participants"] = [str(n) for n in range(8)]
    ledger.append(
        [
            Fact.from_dict(payload),
            fact(30, scope=s, kind="wind", event_id="100m", value={"m/s": 0.2}),
        ]
    )
    stream = list(
        timeline(
            ledger.view(s),
            source="official",
            until=T + 30 * MIN,
            since=T + 30 * MIN,
            leads=[30 * MIN, 30 * MIN],
        )
    )
    assert len(stream) == 3 and isinstance(stream[-1], Deadline)
    assert stream[-1].snapshot == ledger.view(s).snapshot("100m", T + 30 * MIN)
    assert len(stream[-1].snapshot.facts[0].data["participants"]) == 8


def test_deterministic_same_timestamp_events():
    events = [schedule(event_id="b"), schedule(event_id="a"), fact(30, event_id="a")]
    with Ledger(":memory:") as a, Ledger(":memory:") as b:
        left = decisions(a, events)
        right = decisions(b, reversed(events))
    assert [i.snapshot.event_id for i in left] == ["a", "b", "a", "b"]
    assert left == right


@pytest.mark.parametrize("kwargs", [{"since": T + 999 * MIN}, {"leads": []}, {"leads": [0 * MIN]}])
def test_invalid_clock(ledger, kwargs):
    with pytest.raises(ValueError):
        decisions(ledger, [], **kwargs)


def test_cli(tmp_path, capsys):
    db = ["--db", str(tmp_path / "data")]
    scope = ["--scope", "basketball", "nba", "2026"]
    path = tmp_path / "updates.jsonl"
    events = [schedule(), fact(15)]
    path.write_text("".join(json.dumps(e.to_dict()) + "\n" for e in events))
    assert main(db + ["verify"]) == 1
    assert main(db + ["init"]) == 0
    capsys.readouterr()
    assert main(db + ["ingest", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["inserted"] == 2
    assert main(db + ["batches"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == 2
    assert main(db + ["verify"]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] == 2
    edge = (T + 30 * MIN).isoformat()
    assert main(db + ["changes", *scope, "--until", edge]) == 0
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == [
        e.to_dict() for e in events
    ]
    assert main(db + ["snapshot", *scope, "--event", "game", "--at", edge]) == 0
    snapshot = json.loads(capsys.readouterr().out)
    output = tmp_path / "replay.jsonl"
    command = db + [
        "replay",
        *scope,
        "--source",
        "official",
        "--until",
        edge,
        "--output",
        str(output),
    ]
    assert main(command + ["--leads", "-1"]) == 1
    assert not output.exists()
    assert main(command) == 0 and main(command) == 1
    assert json.loads(output.read_text()) == snapshot | {"lead_seconds": 1800}
    assert main(db + ["nba-replay", "2026", "--until", edge]) == 1
    assert main(db + ["nba-replay", "2026", "--until", edge, "--mode", "historical"]) == 0
    assert main(db + ["nba-import", "2020"]) == 1


def test_bad_jsonl_rolls_back(tmp_path, capsys):
    db = tmp_path / "db"
    path = tmp_path / "bad"
    path.write_text(json.dumps(fact().to_dict()) + '\n{"x":1,"x":2}\n')
    assert main(["--db", str(db), "ingest", str(path)]) == 1
    assert "bad:2:" in capsys.readouterr().err
    with Ledger(db) as ledger:
        assert ledger.watermark == 0


def test_example_and_cli_backup(tmp_path, capsys):
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "examples" / "tennis.jsonl"
    db = ["--db", str(tmp_path / "demo.sqlite")]
    dest = str(tmp_path / "copy.sqlite")
    assert main([*db, "ingest", str(source)]) == 0
    assert main([*db, "backup", dest]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                dest,
                "replay",
                "--scope",
                "tennis",
                "demo",
                "2026",
                "--source",
                "organizer",
                "--until",
                "2026-06-01T16:00:00Z",
                "--leads",
                "30",
                "5",
            ]
        )
        == 0
    )
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["lead_seconds"] for r in rows] == [1800, 300]
    assert [r["facts"][1]["value"]["status"] for r in rows] == ["uncertain", "cleared"]
