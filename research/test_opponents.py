import numpy as np
import pytest

from research.opponents import four, grade, history, source, winner
from statseye_lab.efficiency import workload_joint
from statseye_lab.orderstats import couple, order_laws


def test_halftime_incomplete_teams_and_tie_breaks():
    data = tuple(
        map(
            np.array,
            (
                ["g", "g", "g", "g", "g", "h", "h"],
                ["A", "A", "A", "B", "B", "C", "C"],
                ["c", "b", "a", "e", "f", "p", "q"],
                [10, 11, 11, 19, 3, 1, 2],
            ),
        )
    )
    assert source.leaders(*data, False).tolist() == [[2, 3]]
    assert source.leaders(*data, True).tolist() == [[2, 1], [3, 4], [6, 5]]
    data[2][1] = "a"
    with pytest.raises(ValueError):
        source.leaders(*data, False)


def test_conversion_and_sum_against_full_enumeration():
    p = np.array([[0.1, 0.3, 0.6], [0.3, 0.5, 0.2]])
    q = np.array([[0.8, 0.7, 0.4], [0.2, 0.1, 0.65]])
    a, b = [order_laws(v[None]) for v in p]
    for s in (-0.7, 0.3):
        ab = couple(a, b, s)
        out = couple(grade.convert(a, q[:1]), grade.convert(b, q[1:]), s)
        left, right = workload_joint(np.full_like(q, 1 / 3), q) * 3
        expected = left.T @ ab[0] @ right
        np.testing.assert_allclose(out[0], expected)
        sums = np.zeros(5)
        for i, j in np.ndindex(3, 3):
            sums[i + j] += expected[i, j]
        np.testing.assert_allclose(grade.totals(out)[0], sums)
    fp = four.failures(workload_joint(p, q))
    np.testing.assert_allclose(fp.sum(2), workload_joint(p, 1 - q).sum(1), atol=1e-15)


def test_pending_updates_and_symmetry():
    ready = np.array([3, 2, 4, 5])
    week = np.array([0, 0, 2, 4])
    ratios = np.array([[0.5, 3], [0.1, 2], [0.8, 0.5], [1, 1]])
    w = grade.weights(ratios, week, ready)
    assert w[0] == w[1] == 0 and w[2] > 0
    other = ratios.copy()
    other[0] = [1, 0.01]
    assert grade.weights(other, week, ready)[2] == w[2]
    p = np.array([[0.4, 0.6]] * 4)
    y = np.array([1, 0, 1, 1])
    x = dict(coupled=np.ones((4, 2)), independent=np.ones((4, 2)))
    base = winner.forecast(p, y, x, week, ready)
    reverse = winner.forecast(p[:, ::-1], 1 - y, {k: -v for k, v in x.items()}, week, ready)
    for k, v in base.items():
        np.testing.assert_allclose(v, reverse[k][:, ::-1])


def test_grid_mixture_updates_only_released_issued_scores():
    rng = np.random.default_rng(710)
    p = rng.dirichlet(np.ones(3), 30)
    r = rng.uniform(size=p.shape)
    a = np.ones(30, dtype=int)
    b = rng.integers(0, 2, 30)
    x, _ = four.factors(p, r, a, b)
    week = np.arange(30)
    ready = week + 4
    ll, w = four.replay(x, x, week, ready)
    np.testing.assert_allclose(w[:8], 1 / 6)
    np.testing.assert_allclose(
        np.exp(-ll["mix"]), np.sum(w * np.exp(-np.column_stack([ll[k] for k in four.NAMES])), 1)
    )
    altered = {k: v.copy() for k, v in x.items()}
    for v in altered.values():
        v[18:] = v[18:, ::-1]
    other, new = four.replay(altered, x, week, ready)
    np.testing.assert_array_equal(w[:22], new[:22])
    np.testing.assert_allclose(ll["mix"][:18], other["mix"][:18])
    assert (new[22:] != w[22:]).any()


def test_historical_timing_and_validation():
    row = dict(
        tourney_id="cup",
        match_num="1",
        tourney_date="20190708",
        surface="Hard",
        winner_id="A",
        loser_id="B",
        score="7-6(4) 6-1",
        w_bpSaved="1",
        w_bpFaced="8",
        l_bpSaved="4",
        l_bpFaced="7",
    )
    kind, pair = history.parse(row, 2019)
    assert kind == "normal" and len(pair) == 2
    assert pair[0]["ready"] - pair[0]["cut"] == 35 * 86400
    assert history.parse(dict(row, w_bpFaced="9"), 2019) == ("impossible_breaks", [])
    assert history.parse(dict(row, l_bpFaced=""), 2019) == ("missing", [])
    assert history.parse(dict(row, score="W/O"), 2019) == ("walkover", [])


def test_opponent_transfer_releases_only():
    from research.opponents.breaks import densities

    rank = np.eye(6)[:3]
    src = {"raw": (rank, rank), "ready": np.array([2, 6, 9])}
    out = densities(src, np.array([1, 2, 3]))
    np.testing.assert_allclose(out[0], 1)
    np.testing.assert_array_equal(out[1], out[2])
    assert out[1, 0, 0] > 1


def test_nba_team_pooling_and_margins():
    from research.opponents.nba import contribution, density, losses
    from statseye.copula import RankCopula

    teams = np.array(["x", "x", "y"])
    x = np.eye(6)[np.arange(6).reshape(3, 2)]
    x[2, 1] = 0
    counts = contribution(x, teams)
    np.testing.assert_allclose(counts[0, 0, 0].sum(), 1)
    np.testing.assert_allclose(counts[0, 1, 1].sum(), 0)
    np.testing.assert_allclose(counts[1, 1, 1].sum(), 1)
    assert counts[1, 0, 1, 0, 3] == 0.5 and counts[1, 0, 1, 0, 1] == 0
    model = RankCopula(prior=50)
    model.learn(x[:2, 0], x[1::-1, 1], 0.5)
    grid = density(counts)
    np.testing.assert_allclose(grid[1, 0, 1], model.density, atol=1e-11)
    p, q = np.array([0.4]), np.array([0.71])
    y = (np.array([1]), np.array([0]))
    group = tuple(np.array([v]) for v in (1, 0, 1))
    got = losses((p, q), y, grid, group)
    np.testing.assert_allclose(got["log"], -np.log(p - model.both(p, q)))


def test_quote_selection_ignores_labels_and_preserves_ties():
    from research.opponents.nba import select

    q = dict(
        ticker=np.array(["z", "x", "c", "b"]),
        market=np.array([0.45, 0.5, 0.49, 0.49]),
        width=np.array([0.01, 0.05, 0.01, 0.01]),
    )
    who = np.array([1, 1, 1, 1])
    stat = np.array([0, 0, 0, 0])
    assert select(q, who, stat, False).tolist() == [1]
    assert select(q, who, stat, True).tolist() == [3]
