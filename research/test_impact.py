"""Synthetic clocks, signed lineup overlap, prior shrinkage, trades and fallback."""

import numpy as np
import pytest

from research.impact.data import gram
from research.impact.fit import DAY, Ratings, correct, features, rotation


@pytest.mark.parametrize("end", [2880, 3180])
def test_overlap_matches_explicit_signed_stints(end):
    roster = {(i, i // 5): i for i in range(10)}
    roster[(10, 0)] = 10
    rows = [(p, t, 0, 1440 if p == 0 else end, True) for p, t in list(roster)[:-1]]
    rows.append((10, 0, 1440, end, True))
    sign = np.array([1] * 5 + [-1] * 5 + [1])
    x = np.tile(sign, (2, 1))
    x[0, -1] = x[1, 0] = 0
    dt = np.array([1440, end - 1440]) / 2880
    minutes = abs(x).T @ dt * 48
    a, b = gram(rows, roster, sign, minutes)
    np.testing.assert_allclose(a, x.T @ (x * dt[:, None]))
    np.testing.assert_allclose(b, x.T @ dt)
    pm = x.T @ np.array([4, -7])
    np.testing.assert_allclose(pm - 2 * b, x.T @ (np.array([4, -7]) - 2 * dt))
    assert gram(rows[:-1], roster, sign, minutes) is None
    assert gram(rows + [rows[0]], roster, sign, minutes) is None
    assert gram(rows, roster, sign, minutes + 1) is None
    assert gram(rows[:-1] + [(10, 0, 1440, end, False)], roster, sign, minutes) is None
    assert gram(rows[:-1] + [(1, 0, 1440, end, True)], roster, sign, minutes) is None


def test_prior_decays_data_only_and_rejects_a_future_update():
    a = Ratings(2, 4)
    r = {0: (np.arange(2), np.eye(2), np.array([10, -10]))}
    a.update(1, [0], r, [1])
    np.testing.assert_allclose(a.beta, [2, -2])
    a.update(365 * DAY + 1, [], r, [1])
    np.testing.assert_allclose(a.beta, np.array([5, -5]) / 4.5)
    with pytest.raises(ValueError, match="late"):
        Ratings(2, 4).update(1, [0], r, [2])


def test_rotation_retains_departures_and_trades():
    h = {"A": [([1, 2], [3, 2])] * 5, "B": [([3], [5])] * 5}
    projected = (np.array([1, 3, 4]), np.array([[-5, -5], [1, 2], [4, 3]]))
    ids, current, change = rotation(projected, ("A", "B"), h)
    np.testing.assert_array_equal(ids, [1, 2, 3, 4])
    np.testing.assert_array_equal(change[:, 1], [-8, -2, 7, 3])
    np.testing.assert_array_equal(current.sum(0), [0, 0])
    h["B"].pop()
    assert rotation(projected, ("A", "B"), h) is None
    assert rotation(None, ("A", "B"), h) is None


def test_delayed_ratings_and_projected_share_residual():
    # Start Monday, then wait until next Monday before the first player fit.
    cut = 4 * DAY + np.arange(9) * DAY
    g = dict(
        cut=cut,
        ready=cut + 3600,
        release=cut + 2 * DAY,
        home=["A"] * 9,
        away=["B"] * 9,
        spread=np.full(9, 3.0),
    )
    boxes = {i: [("A", [0], [5]), ("B", [1], [5])] for i in range(9)}
    o = {i: (np.arange(3), np.eye(3), np.array([2, -3, 1])) for i in range(9)}
    p = {i: (np.arange(3), np.array([[4, 3], [-5, -5], [1, 2]])) for i in range(9)}
    x = features(g, np.zeros(9), p, boxes, o, 3, 0)
    assert np.isnan(x[:5]).all()
    np.testing.assert_array_equal(x[5:7], 0)
    assert x[7, 1] > 0 and x[7, 3] < 0 and x[7, 4] > 0
    late = features(g, np.zeros(9), p, boxes, o, 3, DAY)
    assert np.isnan(late[5]).all()
    assert late[7, 4] == 0
    assert late[7, 1] < x[7, 1]


def test_correct_same_time_and_missing_forecasts():
    cut = np.array([1, 2, 3, 3, 4, 5])
    release = np.array([3, 4, 5, 5, 6, 7])
    x = np.ones((6, 1))
    x[4] = np.nan
    y = np.array([9, 11, 8, 12, 500, 0])
    p = correct(cut, release, x, y, np.full(6, 8.0), minimum=1)
    np.testing.assert_allclose(p, [8, 8, 9, 9, 8, 10])


def test_movement_uses_only_released_quotes_and_skips_missing():
    from research.impact.movement import infer

    cut = np.array([1, 2, 3, 3, 4, 5])
    ready = np.array([3, 4, 5, 5, 6, 7])
    q = np.full(6, 0.5)
    x = np.ones((6, 1))
    later = np.array([0.53, np.nan, 0.85, 0.93, 0.6, 0.1])
    p = infer(cut, ready, q, later, x, minimum=1)
    np.testing.assert_allclose(
        p, [0.5, 0.5, 0.5 + 0.03 / 1.1, 0.5 + 0.03 / 1.1, 0.5 + 0.03 / 1.1, 0.58]
    )
    later[2:] = 0.1
    np.testing.assert_array_equal(infer(cut, ready, q, later, x, minimum=1)[:5], p[:5])


def test_reprice_is_at_decision_and_independent_of_later_bars():
    from research.impact.latency import predict

    n = 110
    d = dict(
        cut=np.arange(n) * DAY,
        lead=np.tile([[0.4, 0.01, 0], [0.45, 0.01, 0], [0.5, 0.01, 0], [0.54, 0.01, 0]], (n, 1, 1)),
        prices=np.tile([0.535, 0.475], (n, 5, 1)),
    )
    d["prices"][0, 0] = np.nan
    args = (np.full(n, 0.55), np.full(n, 0.04), np.ones(n, bool))
    valid, p, hurdle = predict(d, 1, *args)
    assert not valid[0] and np.isnan(p["full"][0])
    assert valid[1:].all()
    np.testing.assert_allclose(p["carry"][1:], 0.53)
    np.testing.assert_allclose(p["full"][1:101], 0.53)
    assert p["full"][101] > 0.53
    d["prices"][:, 1:] = np.nan
    valid2, p2, hurdle2 = predict(d, 1, *args)
    np.testing.assert_array_equal(valid, valid2)
    np.testing.assert_array_equal(hurdle, hurdle2)
    for k in p:
        np.testing.assert_array_equal(p[k], p2[k])
