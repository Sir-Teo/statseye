from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace as Obj

import pytest

from research.frontier.counts import STATS5
from research.race.store import Store
from research.redistribution import grade, live, pilot
from statseye.core import canonical, digest, instant, stamp

TIP = instant("2026-12-15T00:00:00Z")
DEADLINE = TIP - timedelta(minutes=30)
CUT = DEADLINE - timedelta(seconds=100)
EVENT = "0022600361"
SECOND = timedelta(seconds=1)


def schedule():
    return Obj(
        event_id=EVENT, data=dict(starts_at=stamp(TIP), status="scheduled", participants=["a", "b"])
    )


def players():
    def data(t):
        return dict(
            team=t,
            play=0.5,
            W4=[10.0] * 9,
            pairs=[14.0] * 9,
            mass={k: {stat: [0.4, 0.6] for stat in STATS5} for k in grade.METHODS},
        )

    return dict(p=data("a"), q=data("b"))


def offer():
    return dict(
        player="p",
        stat="pts",
        threshold=1,
        width=0.01,
        published=stamp(DEADLINE - 120 * SECOND),
        mid=0.55,
        expires=stamp(DEADLINE + SECOND),
    )


def receipt(row):
    return dict(
        event=EVENT,
        teams=["a", "b"],
        starts=stamp(TIP),
        cutoff=stamp(CUT),
        finished=stamp(CUT + 2 * SECOND),
        source_finished=row["finished"],
        source=digest(canonical(row)),
        model="W10",
        lead=30,
        week=stamp(instant("2026-12-14T00:00:00Z")),
        report={},
        players={
            p: dict(
                team=t,
                conditional=20.0,
                p={k: 0.5 for k in ("B1", "full", "weekly", "compact", "stripped")},
                design=[0, 0, 0, 0.5],
            )
            for p, t in (("p", "a"), ("q", "b"))
        },
        source_trial="E1",
        lines=[],
    )


def test_live_paired_insertion_and_release(tmp_path, monkeypatch):
    with (
        closing(Store(tmp_path / "e1.sqlite", "E1")) as e1,
        closing(Store(tmp_path / "w10.sqlite", "W10")) as w10,
        closing(Store(tmp_path / "w11.sqlite", "W11")) as w11,
    ):
        row = dict(
            event=EVENT,
            starts=stamp(TIP),
            cutoff=stamp(CUT),
            finished=stamp(CUT + SECOND),
            lines=[],
            watermark=123,
            snapshot="snap",
            teams=["a", "b"],
        )
        e1.append(row)
        w10.append(receipt(row))
        monkeypatch.setattr(pilot, "project_game", lambda *a: players())
        monkeypatch.setattr(pilot, "offers", lambda *a: [offer()])
        args = None, None, None, e1, w10, w11, schedule()
        clock = iter([DEADLINE - SECOND, DEADLINE, DEADLINE + SECOND])
        assert not pilot.issue(*args, clock=lambda: next(clock))
        assert w11.first() is None
        assert pilot.issue(*args, clock=lambda: DEADLINE)
        assert not pilot.issue(*args, clock=lambda: DEADLINE)
        label = Obj(available_at=TIP + timedelta(hours=3), effective_at=TIP)
        monkeypatch.setattr(grade, "facts", lambda *a: ({EVENT: schedule()}, {EVENT: label}))
        monkeypatch.setattr(
            grade, "box", lambda *a: {"a": {"p": [20.0] * 9}, "b": {"other": [30.0] * 9}}
        )
        ready = TIP + timedelta(hours=12)
        assert grade.grade(None, w11, ready - SECOND)["coverage"]["pending"] == [EVENT]
        scores = grade.grade(None, w11, ready)
        assert scores["coverage"]["graded"] == [EVENT]
        assert scores["candidates"] == 2 and scores["active"] == 1 and scores["tight"] == 1
        assert scores["models"]["pairs"]["mae"][0] == 6
        assert scores["models"]["pairs"]["unconditional"][0] == 10
        assert scores["quotes"]["pairs"]["brier"] == pytest.approx(0.16)


def test_quote_must_be_actionable_at_target_time():
    q = offer()
    assert grade.tight(q, DEADLINE)
    for invalid in [
        dict(q, expires=stamp(DEADLINE)),
        dict(q, published=stamp(DEADLINE + SECOND)),
        dict(q, published=stamp(DEADLINE - 121 * SECOND)),
        dict(q, width=0.011),
    ]:
        assert not grade.tight(invalid, DEADLINE)


def test_recover_turnovers_without_mutating_ledger(monkeypatch):
    value = dict(
        teams={"a": {}},
        players={"p": dict(team_id="a", min=13, pts=6, reb=3, ast=1, fg3m=0, fga=7, fta=0)},
    )
    monkeypatch.setattr(live, "final", lambda *a: Obj(value=value))
    lookup = Obj(player=lambda _: "p", team=lambda _: "a")
    person = dict(athlete=dict(displayName="P"), stats=["13", "2"], didNotPlay=False)
    stats = dict(keys=["minutes", "turnovers"], athletes=[person])
    raw = dict(boxscore=dict(players=[dict(statistics=[stats])]))
    actual = live.recover(raw, {}, EVENT, value, lookup)
    assert actual["a"]["p"][7] == 9 and "tov" not in value["players"]["p"]
    stats["keys"] = ["minutes", "other"]
    with pytest.raises(KeyError):
        live.recover(raw, {}, EVENT, value, lookup)
    with pytest.raises(ValueError, match="source box mismatch"):
        live.recover(raw, {}, EVENT, {}, lookup)
