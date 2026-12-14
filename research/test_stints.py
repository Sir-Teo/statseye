from contextlib import closing
from datetime import timedelta
from itertools import combinations
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from research.frontier.counts import STATS5
from research.race.store import Store
from research.stints import fit, grade, history, live, pilot
from statseye.core import instant, stamp

TIP = instant("2026-12-15T00:00:00Z")
D = TIP - grade.LEAD
S = timedelta(seconds=1)
C = D - 100 * S
EVENT = "0022600361"


def test_substitution_clock_and_overtime():
    base = [(p, 0, 3180) for p in "abcd"]
    parts = history.team_stints(base + [("x", 0, 600), ("y", 600, 3180)])
    assert parts["y"][0] == 10 and parts["y"][4] == 1
    assert parts["y"][5:9].tolist() == [2, 12, 12, 12]
    assert parts["x"][9] == 0 and parts["y"][9] == 1
    np.testing.assert_equal(sum(v[12:] for v in parts.values()), np.full(24, 5))
    for extra in [
        [("a", 0, 3180)],
        [("x", 0, 3179)],
        [("x", 10, 0)],
        [("x", 0, 3000), ("y", 2900, 3180)],
    ]:
        assert history.team_stints(base + extra) is None
    role, stint = history.aggregate(
        ["x", "z"], [({"x"}, {"x", "y"}, parts), (set(), set(), None)], np.ones(2)
    )
    assert role[0, 2] == 0.5 and stint[0, 48] == 1 and stint[1, 48] == 0


def test_clock_excludes_unreleased_and_current_even_if_listed():
    data = {(str(i), "t"): i for i in range(32)}
    data[EVENT, "t"] = "current"
    ready = {str(i): C + (i - 30) * S for i in range(32)}
    ready[EVENT] = C
    assert live.past(dict(ready=ready, data=data), EVENT, "t", C) == list(range(1, 31))


def test_five_starters_against_explicit_conditioning():
    play = np.array([0.4, 0.8, 1, 0.95, 0.2, 0.5])
    p = np.array([0.32, 0.99, 0.95, 0.35, 0.85, 0.9])

    def enumerate_five(prob):
        pool = np.r_[prob, np.full(5, 0.02)]
        selected = np.array(
            [np.isin(np.arange(len(pool)), list(c)) for c in combinations(range(len(pool)), 5)]
        )
        return np.average(
            selected, axis=0, weights=np.prod(np.where(selected, pool, 1 - pool), axis=1)
        )[: len(p)]

    a, b = fit.slots(np.zeros(len(p)), play, p)
    np.testing.assert_allclose(a, enumerate_five(play * p))
    for i in range(len(p)):
        w = play.copy()
        w[i] = 1
        assert b[i] == pytest.approx(enumerate_five(w * p)[i])
    with pytest.raises(ValueError):
        fit.slots(np.zeros(len(p)), play * 2, p)


def observed():
    roster = {
        k: dict(position="F", lineupStatus="Confirmed", rosterStatus="Active") for k in "pqrst"
    }
    return Obj(
        source=live.SOURCE,
        kind="lineup",
        subject="a",
        revision=3,
        basis="recorded",
        withdrawn=False,
        received_at=C - S,
        available_at=C,
        published_at=None,
        data=dict(players=roster, game_status=1),
    )


def news(f, beat=C):
    return live.confirmations(Obj(cutoff=C, facts=[f]), ["a", "b"], beat)


def test_fresh_receipts_and_publication():
    assert news(observed(), C - 150 * S)["a"]["five"] == list("pqrst")
    assert not news(observed(), C - 151 * S) and not news(observed(), C + S)
    for k, v in [
        ("published_at", C + S),
        ("available_at", C + S),
        ("received_at", C - 2701 * S),
        ("received_at", None),
        ("published_at", C - 2701 * S),
        ("withdrawn", True),
        ("basis", "reconstructed"),
    ]:
        f = observed()
        setattr(f, k, v)
        assert not news(f)


def test_unconfirmed_or_contradictory_team():
    for k, v in [("position", ""), ("lineupStatus", "Expected"), ("rosterStatus", "Inactive")]:
        f = observed()
        f.data["players"]["p"][k] = v
        assert not news(f)
    f = observed()
    f.data["players"]["z"] = f.data["players"]["p"]
    assert not news(f)
    f = observed()
    f.data["game_status"] = 2
    assert not news(f)


def test_paired_issue_and_release(monkeypatch, tmp_path):
    teams = ["a", "b"]
    s = Obj(event_id=EVENT, data=dict(starts_at=stamp(TIP), status="scheduled", participants=teams))

    def row(t):
        return dict(
            event=EVENT,
            teams=teams,
            starts=stamp(TIP),
            cutoff=stamp(t),
            finished=stamp(t + S),
            heartbeat=stamp(t),
            lines=[],
            snapshot="snap",
            watermark=5,
        )

    def player(t):
        pmf = {stat: [0.4, 0.6] for stat in STATS5}
        return dict(
            team=t,
            play=0.5,
            starter=0.2,
            W11=[10] * 9,
            pregame=[11] * 9,
            confirmed=[12 if t == "a" else 11] * 9,
            mass={k: pmf for k in grade.METHODS},
        )

    players = dict(p=player("a"), z=player("b"))
    old = dict(
        row(C - grade.LEAD),
        model="W11",
        receipt_finished=stamp(C - grade.LEAD),
        players={
            "p": dict(
                team="a",
                play=0.5,
                W4=[10] * 9,
                pairs=[10] * 9,
                mass={k: players["p"]["mass"]["W11"] for k in ("W4", "pairs")},
            )
        },
    )
    line = dict(
        player="p",
        stat="pts",
        threshold=1,
        width=0.01,
        mid=0.55,
        published=stamp(D - 120 * S),
        expires=stamp(D + S),
    )
    monkeypatch.setattr(pilot, "offers", lambda *a: [line])
    monkeypatch.setattr(pilot, "project_game", lambda *a: (players, news(observed())))
    with (
        closing(Store(tmp_path / "base", "W11")) as base,
        closing(Store(tmp_path / "src", "E1")) as src,
        closing(Store(tmp_path / "dest", "W12")) as dest,
    ):
        args = None, None, None, src, base, dest, s
        src.append(row(C))
        assert not pilot.issue(*args, clock=lambda: D)
        base.append(old)
        ticks = iter((D - S, D, D + S))
        assert not pilot.issue(*args, clock=lambda: next(ticks))
        assert pilot.issue(*args, clock=lambda: D)
        assert not pilot.issue(*args, clock=lambda: D)
        truth = dict(p=dict(team_id="a", min=12, **{k: 1 for k in STATS5}))
        label = Obj(data=dict(players=truth), effective_at=TIP, available_at=TIP + S)
        monkeypatch.setattr(grade, "facts", lambda *a: ({EVENT: s}, {EVENT: label}))
        ready = TIP + timedelta(hours=12)
        assert grade.grade(None, dest, ready - S)["coverage"]["pending"] == [EVENT]
        scored = grade.grade(None, dest, ready)
        assert scored["games"] == 1 and scored["confirmed_only"]["candidates"] == 1
        all_rows = scored["all_players"]
        assert all_rows["active"] == 1 and all_rows["candidates"] == 2
        assert all_rows["quotes"]["confirmed"]["brier"] == pytest.approx(0.16)
        assert all_rows["models"]["confirmed"]["minutes_mae"] == 0
        invalid = dest.latest(EVENT)
        invalid["players"]["z"]["confirmed"][0] = 12
        with pytest.raises(ValueError, match="unconfirmed"):
            grade.check(invalid, s, "W12")
