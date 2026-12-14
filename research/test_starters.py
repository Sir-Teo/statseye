import json
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from research.race.store import Store
from research.starters import grade, pilot, project
from research.starters.audit import five, observed
from research.starters.injuries import collect, parse
from statseye.core import instant, stamp

TIP = instant("2026-12-15T00:00:00Z")
CUT = TIP - timedelta(minutes=31)


def test_positions_and_freshness():
    roster = {
        str(i): dict(position="G", lineupStatus="Expected", rosterStatus="Active") for i in range(5)
    }
    row = dict(players=roster, game_status=1)
    roster["other"] = dict(position="", lineupStatus="Confirmed", rosterStatus="Active")
    assert five(row)[0] == "projected"
    for p in roster.values():
        p["lineupStatus"] = "Confirmed"
    assert five(row)[0] == "confirmed"
    roster["1"]["rosterStatus"] = "Inactive"
    assert five(row) is None
    earlier = CUT - timedelta(seconds=15)
    rows = [
        (earlier, earlier, True, {"a": 1}),
        (CUT, CUT, False, {"a": 2}),
        (TIP, TIP, True, {"a": 3}),
    ]
    assert observed(rows, CUT, False) == {"a": 2}
    assert observed(rows, CUT, True) == {"a": 1}
    assert not observed(rows, CUT + timedelta(seconds=151), False)


def test_confirmation_changes_only_optional_model():
    ids = np.array(list("abcdefghij"))
    play = np.full(10, 0.8)
    c = np.full(10, 0.5)

    def estimate(mode):
        return project.team_predictions(
            ids, play, c, c, None if not mode else dict(ids=list("abcde"), status=mode)
        )

    blind, soft, hard = [estimate(k) for k in (None, "projected", "confirmed")]
    assert blind["lineup"] == blind["calibrated"] == soft["calibrated"] == hard["calibrated"]
    assert soft["lineup"]["f"] < soft["lineup"]["a"] <= 0.8
    assert hard["lineup"]["f"] == 0 and hard["lineup"]["a"] == 1


def test_deadline_duplicate_and_tamper(monkeypatch, tmp_path):
    s = SimpleNamespace(
        event_id="0021",
        data=dict(starts_at=stamp(TIP), participants=["home", "away"], status="scheduled"),
    )
    old = dict(
        model="upstream",
        event=s.event_id,
        starts=stamp(TIP),
        cutoff=stamp(CUT),
        finished=stamp(CUT),
        teams=s.data["participants"],
        snapshot="abc",
        watermark=5,
    )
    src = SimpleNamespace(trial="upstream", latest=lambda _: old, rows=lambda *_: iter([old]))
    monkeypatch.setattr(pilot, "check", lambda *a: None)
    monkeypatch.setattr(grade, "check", lambda *a: None)
    monkeypatch.setattr(pilot, "derive", lambda *a: dict(players={"a": 1}))
    monkeypatch.setattr(grade, "derive", lambda *a: dict(players={"a": 1}))
    store = Store(tmp_path / "trial.sqlite", "trial")
    try:
        assert not pilot.issue(s, src, store, {}, [], clock=iter([CUT, TIP]).__next__)
        assert not pilot.admissible(s, dict(old, cutoff=stamp(CUT - timedelta(minutes=3))), CUT)
        assert pilot.issue(s, src, store, {}, [], clock=lambda: CUT)
        assert not pilot.issue(s, src, store, {}, [], clock=lambda: CUT)
        row = store.latest(s.event_id)
        grade.verify(row, "trial", s, src, {}, [])
        with pytest.raises(ValueError):
            grade.verify(dict(row, players={"a": 2}), "trial", s, src, {}, [])
        s.data["status"] = "started"
        assert not pilot.admissible(s, old, CUT)
    finally:
        store.close()


def test_injuries_status_integrity(tmp_path):
    team = dict(id="1", displayName="Club")
    athlete = dict(team=team, displayName="Name")
    item = dict(
        id="2",
        athlete=athlete,
        date="2026-12-14T18:00Z",
        status="Out",
        details=dict(fantasyStatus=dict(abbreviation="GTD")),
    )
    data = dict(
        timestamp=stamp(CUT),
        status="success",
        season=dict(year=2027, type=2),
        injuries=[dict(team, injuries=[item])],
    )
    lookup = SimpleNamespace(team=lambda _: "A", player=lambda _: "42")
    body = json.dumps(data).encode()
    row = collect(lookup, tmp_path, request=lambda url: (body, CUT), clock=lambda: CUT)
    assert row["n"] == 1 and row["conflicts"] == ["Name"]
    assert (tmp_path / (row["sha256"] + ".gz")).exists()
    assert parse(body, lookup, CUT, CUT)["players"]["42"]["fantasy"] == "GTD"
    with pytest.raises(ValueError):
        parse(body, lookup, CUT, TIP)
    data["injuries"][0]["injuries"].append(dict(item, id="3"))
    with pytest.raises(ValueError):
        parse(json.dumps(data), lookup, CUT, CUT)
    row = collect(lookup, tmp_path, request=lambda url: (body, CUT), clock=lambda: TIP)
    assert row["n"] == 0 and "error" in row


def test_expected_outside_starters():
    from research.starters.outside import allocation

    group = np.repeat(np.arange(3), 6)
    play = np.repeat([0.3, 0.98, 0.9], 6)
    q, missing = allocation(group, play, np.full(18, 0.75), np.array([1.0, 0.4, 5.0]))
    np.testing.assert_allclose(missing, [3.2, 0.4, 5.0])
    np.testing.assert_allclose(q.reshape(3, -1).sum(1) + missing, 5)
    assert (q <= play).all()
    with pytest.raises(ValueError):
        allocation(group, play, np.full(18, 0.5), np.array([1.0, 0.0, -1.0]))


def test_external_uses_completed_poll_prefix(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "LIVE", tmp_path)
    monkeypatch.setattr(project, "raw", lambda q: q["sha256"])
    one = {
        str(i): dict(position="G", lineupStatus="Expected", rosterStatus="Active") for i in range(5)
    }

    def fake(data, catalog, day):
        assert data == "a"
        yield SimpleNamespace(event="002", subject="team", value=dict(game_status=1, players=one))

    monkeypatch.setattr(project, "lineups", fake)

    def poll(t, sha):
        return (
            json.dumps(
                dict(
                    finished=stamp(t),
                    requests=[
                        dict(
                            url="00_daily_lineups_20261214.json",
                            requested_at=stamp(t),
                            received_at=stamp(t),
                            response_at=stamp(t),
                            sha256=sha,
                        )
                    ],
                )
            )
            + "\n"
        )

    path = tmp_path / "polls-2026-12-14.jsonl"
    path.write_text(poll(CUT, "a") + poll(TIP, "b") + "{")
    found, meta = project.external(None, "2026-12-14", "002", CUT)
    assert meta["sha256"] == "a" and found["team"]["status"] == "projected"
    assert project.external(None, "2026-12-14", "002", CUT + timedelta(seconds=151)) == ({}, None)
