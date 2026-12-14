"""Time ordering, role controls and real SQLite handoffs for the matchup comparison."""

from contextlib import ExitStack, closing
from datetime import timedelta
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from research.matchups import pilot
from research.matchups.control import league
from research.matchups.export import query
from research.matchups.state import DAY, past, rotate, styles, surprises
from research.race.store import Store
from statseye.core import canonical, digest, instant, stamp


def test_opponent_history_and_same_player_cutoff():
    ids = np.array(["a", "b", "c", "a", "a"])
    clubs = np.array(["x", "x", "y", "x", "x"])
    cut = np.array([1, 1, 1, 5, 5 + 60 * DAY])
    ready = np.array([5, 5, 4, np.inf, np.inf])
    style = np.array([[0.0], [2.0], [0.0], [0.0], [0.0]])
    y = np.array([2.0, 4.0, 100.0, 23.0, 55.0])[:, None]
    x = past(clubs, ids, cut, ready, style, y, defense=True, chunk=2)
    assert not x[:3].any()
    np.testing.assert_allclose(
        x[3, :, 0], [6 / 102, (2 + 4 * np.exp(-2)) / (26 + np.exp(-2)), 2 / 3]
    )
    np.testing.assert_allclose(
        x[4, :, 0], [3 / 101, (1 + 2 * np.exp(-2)) / (25.5 + 0.5 * np.exp(-2)), 1 / 2.5]
    )
    np.testing.assert_allclose(x, past(clubs, ids, cut, ready, style, y, defense=True, chunk=1))
    with pytest.raises(ValueError, match="clock"):
        past(clubs, ids, cut, cut, style, y, defense=True)


def test_league_masks_future_values_inside_batches():
    cut = np.array([1.0, 2.0, 3.0, 9.0, 9.0, 10.0])
    release = np.array([3.0, 7.0, 5.0, 10.0, np.inf, np.inf])
    x = np.zeros((6, 4))
    y = np.arange(1.0, 7.0)[:, None]
    expected = np.zeros_like(y)
    for i, t in enumerate(cut):
        sel = release <= t
        weight = np.exp2((release[sel] - t) / (60 * DAY))
        expected[i, 0] = weight @ y[sel, 0] / (750 + weight.sum())
    for n in (1, 2, 6):
        np.testing.assert_allclose(league(cut, release, x, y, n), expected)


def test_style_control_and_adjusted_error():
    m = np.array([[0.0, 0, 0, 0, 0], [36.0, 17, 6.5, 4, 2]])
    np.testing.assert_allclose(styles(m), 0)
    with pytest.raises(ValueError, match="production"):
        styles(-m)
    x = rotate(np.array([2, 1, 2, 1, 3]), np.arange(5))
    assert x.tolist() == [2, 3, 0, 1, 4]
    miss = surprises(
        np.array([[14.0, 8, 0, 2, 1, 10]]),
        np.array([10]),
        np.array([[6.0, 0, 0, 0, 0]]),
        np.ones((1, 5)),
    )
    assert miss[0, 0].tolist() == [2.0, 0.0]
    assert miss[0, 4].tolist() == [4.0, 4.0]


def test_frozen_query_equals_batched_history_with_pending_players():
    rng = np.random.default_rng(37)
    cut = np.arange(20) * 3600
    release = cut + 7200
    team = np.array(list("ABBA" * 5))
    opp = np.where(team == "A", "B", "A")
    pid = np.arange(20) % 5
    style = rng.normal(size=(20, 4))
    values = rng.normal(size=(20, 5, 2))
    model = dict(team=team, opponent=opp, pid=pid, style=style, ready=release, errors=values)
    args = pid, cut, release, style, values
    batch = np.concatenate(
        [past(team, *args, defense=False), past(opp, *args, defense=True)], axis=1
    )
    for i, t in enumerate(cut):
        case = slice(i, i + 1)
        np.testing.assert_allclose(
            query(model, team[case], opp[case], pid[case], style[case], t), batch[case], atol=1e-14
        )


def test_paired_chain_and_grading(tmp_path, monkeypatch):
    tip = instant("2026-12-15T00:00:00Z")
    sec = timedelta(seconds=1)
    deadline = tip - pilot.LEAD
    event = "0022600355"
    s = Obj(
        event_id=event, data=dict(participants=["a", "b"], status="scheduled", starts_at=stamp(tip))
    )
    mass = {k: [0.5, 0.5] for k in pilot.STATS5}
    row = dict(
        model="bundle",
        event=event,
        teams=["a", "b"],
        starts=stamp(tip),
        cutoff=stamp(deadline - 60 * sec),
        finished=stamp(deadline - 50 * sec),
        watermark=2,
        snapshot="v",
        lines=[],
    )
    v = dict(team="a", play=1.0, W4=[1.0] * 9, pairs=[1.0] * 9, mass=dict(W4=mass, pairs=mass))
    offer = dict(
        published=stamp(deadline - 60 * sec),
        expires=stamp(deadline + 60 * sec),
        mid=0.5,
        width=0.01,
        player="x",
        stat="pts",
        threshold=1,
    )
    parent = dict(
        row,
        model="up",
        players=dict(x=v),
        source=digest(canonical(row)),
        lines=[offer],
        receipt_finished=stamp(deadline - 35 * sec),
        finished=stamp(deadline - 30 * sec),
    )
    w17 = dict(
        row,
        parent=digest(canonical(parent)),
        model="W17",
        finished=stamp(deadline - 20 * sec),
        players=dict(x=dict(team="a", mass={k: mass for k in pilot.previous.METHODS})),
    )
    adjusted = dict(x=dict(team="a", mass={k: [0.25, 0.75] for k in pilot.STATS5}))
    monkeypatch.setattr(pilot, "forecast", lambda *_: adjusted)
    with ExitStack() as stack:
        src, early, base, dest = [
            stack.enter_context(closing(Store(tmp_path / k, k)))
            for k in ("source", "up", "W17", "W19")
        ]
        stores = src, early, base
        src.append(row)
        early.append(parent)
        args = (None, Obj(model="bundle"), {}, stores, dest, s)
        assert not pilot.issue(*args, clock=lambda: deadline)
        base.append(w17)
        times = iter([deadline - sec, deadline + sec])
        assert not pilot.issue(*args, clock=lambda: next(times))
        assert dest.first() is None
        assert pilot.issue(*args, clock=lambda: deadline)
        assert not pilot.issue(*args, clock=lambda: deadline)
        with pytest.raises(ValueError, match="unpaired"):
            pilot.verify(dest.latest(event), dict(w17, watermark=99), "W19", deadline)
        with pytest.raises(ValueError, match="invalid mass"):
            bad = dict(x=dict(team="a", mass={k: [0.5, 0.5, 0] for k in pilot.STATS5}))
            pilot.verify(dict(dest.latest(event), players=bad), w17, "W19", deadline)
        label = Obj(
            event_id=event,
            effective_at=tip,
            available_at=tip + timedelta(hours=13),
            data=dict(players=dict(x=dict(team_id="a", min=15, pts=1, reb=0, ast=0, fg3m=0))),
        )

        def grade(at):
            return pilot.grade({event: s}, {event: label}, stores, dest, at, "bundle")

        assert grade(tip + timedelta(hours=12))["coverage"] == dict(pending=[event])
        assert grade(label.available_at)["errors"][event] == "incomplete box"
        label.data["players"]["z"] = dict(team_id="b", min=10)
        result = grade(label.available_at)
        assert result["coverage"] == dict(graded=[event])
        assert result["brier"] == dict(midpoint=0.25, W17=0.25, W19=0.0625)
        assert result["rps"]["W19"]["pra"] == 0.0625
        src.append(dict(row, finished=stamp(deadline - sec)))
        assert grade(label.available_at)["coverage"] == dict(missed=[event])


def test_central_thresholds_use_only_the_parent_probabilities():
    from research.matchups.selection import score

    base = np.array([[0.25, 0.5, 0.25], [0.9, 0.05, 0.05]])
    full = np.array([[0.05, 0.45, 0.5], [0.4, 0.3, 0.3]])
    result = score(base, full, np.array([1, 0]))
    assert result["strike"].tolist() == [1, 1]
    assert result["fallback"].tolist() == [False, True]
    np.testing.assert_allclose(
        result["central"], [[0.25**2, (0.05**2 + 0.5**2) / 2], [0.1**2, 0.6**2]]
    )
    np.testing.assert_allclose(result["nearest"], [[0.25**2, 0.05**2], [0.1**2, 0.6**2]])
    other = score(base, full, np.array([0, 2]))
    for k in ("strike", "fallback"):
        np.testing.assert_array_equal(result[k], other[k])
