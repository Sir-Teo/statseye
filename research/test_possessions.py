"""Clock, roster integrity, sufficient statistics and probability checks."""

import numpy as np
import pytest

from research.possessions.data import lineup, validate
from research.possessions.fit import BASE, DAY, equations, ratings, solve
from research.possessions.isolation import columns, embargo, rotate
from research.possessions.market import tail
from research.possessions.players import context


def test_grouped_ridge_matches_per_possession_fit():
    line = np.array([np.arange(10), np.r_[5:10, 0:5]])
    counts = np.array([2, 1])
    y = np.array([[2.0, 0, 1, 0], [0, 1, 0, 0], [3, 0, 1, 1]])
    rows = np.array([0, 0, 1])
    weight = np.array([0.75, 1])
    sign = np.array([1, -1])
    gram, rhs = equations(
        line, counts, np.vstack((y[0] + y[1], y[2])), np.array([0, 1]), np.array([2, 2]), 10, weight
    )
    x = np.zeros((3, 20))
    for i, r in enumerate(rows):
        x[i, line[r, :5]] = 1
        x[i, line[r, 5:] + 10] = 1
    v = y - BASE
    v[:, 0] -= 0.01 * sign[rows]
    np.testing.assert_allclose(gram.toarray(), x.T @ (weight[rows, None] * x))
    np.testing.assert_allclose(rhs, x.T @ (weight[rows, None] * v))
    beta = solve(gram, rhs, np.zeros_like(rhs))
    np.testing.assert_allclose(
        beta, np.linalg.solve(gram.toarray() + 3000 * np.eye(20), rhs), atol=1e-12
    )


def test_score_audit_and_player_identity():
    names = [str(i) for i in range(10)]
    a, b = [", ".join(f"{k} Name" for k in part) for part in (names[:5], names[5:])]
    assert lineup(None) == lineup(a.replace("1 Name", "0 Name")) == ()
    rows = [
        ["H", "A", a, b, 98, 110, 4, 1, 12, 89, 28],
        ["A", "H", b, a, 99, 100, 4, 1, 12, 81, 37],
    ]

    def check(y):
        return validate(
            rows,
            ("H", "A"),
            (set(names[:5]), set(names[5:])),
            dict(zip(names, range(10), strict=True)),
            np.array(y),
        )

    assert check([110, 100])[0] == "exact"
    assert check([110, 100])[1][1] == 98.5
    assert check([109, 101])[0] == "relaxed"
    assert check([108, 102])[0] == "score"
    rows[0][2] = b
    assert check([110, 100])[0] == "identity"
    rows[0][2] = None
    assert check([110, 100])[0] == "lineup"
    rows[0][1] = "H"
    assert check([110, 100])[0] == "team"


def test_monday_eligibility_and_delayed_imputation():
    cut = 4 * DAY + np.array([0, 1, 7, 7, 14]) * DAY
    p = np.tile(np.arange(10), 5)
    d = dict(
        cut=cut,
        ready=cut + 6.5 * DAY,
        person=np.arange(10),
        gi=np.arange(5),
        players=p.reshape(5, 10),
        side=np.zeros(5, int),
        n=np.ones(5),
        y=np.tile([3.0, 0, 1, 1], (5, 1)),
        bonus=np.zeros(5),
        pg=np.repeat(np.arange(5), 10),
        club=np.repeat(np.arange(10), 5),
        w=np.ones(50),
        player=p,
        pace=np.full(5, 105.0),
        home=["a"] * 5,
        away=["b"] * 5,
        exact=np.ones(5, bool),
    )
    x, own, log = ratings(d)
    assert log[1]["added"] == 1 and log[1]["last"] == d["ready"][0]
    assert not x[:2].any() and not own[:20].any()
    np.testing.assert_array_equal(x[2], x[3])
    assert x[2, 0, 0] > 0 and x[2, 1, 4] > 0 and x[2, 0, 8] == 5
    assert x[2, 0, 4] == x[2, 1, 0] == 0
    assert not ratings(d, lag=DAY)[0][:4].any()
    assert not ratings(d, embargo=np.full(5, cut[-1] + 1))[0].any()
    d["exact"][0] = False
    assert not ratings(d)[0][:4].any()
    assert ratings(d, relaxed=True)[0][2, 0, 8] == 5


def test_pregame_own_exclusion_and_opponent():
    p = dict(
        pg=np.array([0, 0]),
        club=np.array([0, 1]),
        w=np.array([0.5, 0.3]),
        event=np.array(["tip"]),
        cut=np.array([1]),
        person=np.array(["x", "y"]),
        player=np.array([0, 1]),
        home=np.array(["a"]),
        away=np.array(["b"]),
    )
    d = dict(
        pid=p["person"], team=np.array(["a", "b"]), event=np.array(["tip", "tip"]), cut=np.ones(2)
    )
    r = dict(x=np.arange(18).reshape(1, 2, 9), own=np.full((2, 8), 2.0))
    z = context(p, d, None, r)
    np.testing.assert_array_equal(z[0, :2], [8, 17])
    np.testing.assert_array_equal(z[0, 10:18], np.arange(8) - 1)
    np.testing.assert_array_equal(z[1, 18:], np.arange(8))
    d["team"][0] = "b"
    with pytest.raises(ValueError, match="player side"):
        context(p, d, None, r)


def test_holdout_clock_and_control_mapping():
    ts = np.array(["2025-11-01", "2026-04-13", "2026-10-16"], dtype="datetime64[s]").astype(int)
    expected = np.array(["2026-07-01", "2026-07-01", "2027-07-01"], dtype="datetime64[s]").astype(
        int
    )
    np.testing.assert_array_equal(embargo(ts), expected)
    np.testing.assert_array_equal(rotate(np.array([2, 1, 2, 2, 1, 3])), [2, 4, 3, 0, 1, 5])
    spec = columns(12)
    assert set(spec["offense"][0]) & set(spec["defense"][0]) == set(range(14))
    assert np.array_equal(spec["opponent"][0][-8:], np.arange(30, 38))


def test_offer_probability_includes_strike_and_boundary():
    p = np.tile([0.1, 0.2, 0.7], (4, 1))
    np.testing.assert_allclose(tail(p, np.array([0, 1, 2, 3])), [1, 0.9, 0.7, 0])
    with pytest.raises(ValueError, match="strike"):
        tail(p, np.full(4, -1))


def test_aggregate_rates_wait_for_both_labels_and_orient_sides():
    from research.possessions.team import history

    cut = np.array([4, 11, 18]) * DAY
    d = dict(
        gi=np.array([0, 0]),
        side=np.array([0, 1]),
        n=np.array([100, 100]),
        y=np.array([[121, 13, 90, 37], [101, 13, 90, 37]]),
        cut=cut,
        bonus=np.full(3, 2),
        ready=cut + DAY,
        home=["a", "a", "b"],
        away=["b", "b", "a"],
        exact=np.array([True, False, False]),
    )
    x = history(d)
    assert not x[0].any()
    assert x[1, 0, 0] == pytest.approx(6 / 11) and x[1, 0, 4] == pytest.approx(-12 / 11)
    np.testing.assert_array_equal(x[1], x[2, ::-1])


def test_live_unknown_rating_and_weights():
    from research.possessions.live import matchup

    model = dict(
        players=["1", "2"],
        effects=np.array([[1.0] * 8, [2.0] * 8]),
        teams=["A", "B"],
        pace=[1.0, 2.0],
    )
    ids = ["1", "2", "3"]
    clubs = np.array(["A", "B", "B"])
    x = matchup(model, ids, clubs, ["A", "B"], np.ones(3), np.array([24.0, 30.0, 20.0]))
    np.testing.assert_allclose(x[0, 18:], 6.0)
    np.testing.assert_allclose(x[2, 2:10], 0)
    np.testing.assert_allclose(x[2, 10:18], 6.0)
    np.testing.assert_allclose(x[1, 18:], 5.0)
    with pytest.raises(ValueError, match="empty projection"):
        matchup(model, ids, clubs, ["A", "B"], np.zeros(3), np.ones(3))


def test_paired_decision_clocks_hashes_and_maturity(tmp_path, monkeypatch):
    from contextlib import ExitStack, closing
    from datetime import timedelta
    from types import SimpleNamespace as Obj

    from research.possessions import pilot
    from research.race.store import Store
    from statseye.core import canonical, digest, instant, stamp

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
    output = dict(x=dict(team="a", mass={k: mass for k in pilot.METHODS}))
    monkeypatch.setattr(pilot, "forecast", lambda *_: output)
    a = dict(versions=dict(source="source", W11="up"))
    with ExitStack() as stack:
        src, feed, dest = [
            stack.enter_context(closing(Store(tmp_path / k, k))) for k in ("source", "up", "new")
        ]
        src.append(row)
        feed.append(parent)
        args = (None, Obj(model="bundle"), a, src, feed, dest, s)
        times = iter([deadline - sec, deadline + sec])
        assert not pilot.issue(*args, clock=lambda: next(times))
        assert dest.first() is None
        with pytest.raises(ValueError, match="unpaired source"):
            pilot.verify_parent(row, parent, s, "source", "up")
        assert pilot.issue(*args, clock=lambda: deadline)
        assert not pilot.issue(*args, clock=lambda: deadline)
        label = Obj(
            event_id=event,
            effective_at=tip,
            available_at=tip + 3600 * sec,
            data=dict(players=dict(x=dict(team_id="a", min=12, pts=1, ast=0, reb=0, fg3m=0))),
        )

        def grade(at):
            return pilot.grade({event: s}, {event: label}, src, feed, dest, at, "bundle")

        assert grade(tip + sec)["coverage"] == dict(pending=[event])
        result = grade(tip + timedelta(hours=12))
        assert result["games"] == 1 and result["appearances"] == 1 and result["tight"] == 1
        assert result["brier"]["full"] == 0.25
        assert result["rps"]["full"]["pra"] == 0.25
        with pytest.raises(ValueError, match="unpaired decision"):
            pilot.verify(dest.latest(event), dict(parent, watermark=3), "new", deadline)
