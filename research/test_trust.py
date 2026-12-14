"""Synthetic challenges for the W26–30 replay and exported price model."""

import numpy as np
import pytest

from research.trust.export import source_id
from research.trust.games import american
from research.trust.margins import anchors, simulate
from research.trust.pool import inputs, pool, validate
from research.trust.props import binary, fit, sibling
from research.trust.transfer import controls, forecast, price
from research.trust.width import distributed
from research.trust.width import fit as split


def test_asof_pool_matches_closed_form_and_ignores_unplayed():
    t = np.array([0, 1, 2, 2, 5, 6])
    d = dict(
        cut=t,
        ready=t + 2,
        keys=[("p",)] * len(t),
        market=binary(np.full(len(t), 0.5)),
        sports=binary(np.full(len(t), 0.8)),
        target=binary(np.array([1, np.nan, 0, 0, 1, 1])),
    )
    x, r = inputs(d)
    pred, w = pool(d, r, x[:, :1])
    assert np.isinf(r[1])
    np.testing.assert_allclose(w[:4], [0, 0, 0.15 / 2.09, 0.15 / 2.09])
    np.testing.assert_array_equal(w[4:], 0)
    np.testing.assert_allclose(pred[:, 1], 0.5 + 0.3 * w)
    x2, r2 = inputs(d, 10)
    np.testing.assert_array_equal(pool(d, r2, x2)[1], 0)
    with pytest.raises(ValueError):
        inputs(d | dict(ready=t))


@pytest.mark.parametrize("a", [[0.7, 0.3], [[0.7, np.nan]], [[0, 2]], [[-0.3, 1.3]], [[0.2, 0.2]]])
def test_no_partial_probability_vectors(a):
    with pytest.raises(ValueError):
        validate(np.array(a), True)


def test_movements_stay_with_same_player_and_time():
    other, n = sibling(
        np.array(["g"] * 4), np.array(["p", "p", "p", "b"]), np.array([0, 0, 1, 0]), np.arange(4.0)
    )
    np.testing.assert_array_equal(other, [1.0, 0, 0, 0])
    np.testing.assert_array_equal(n, [1, 1, 0, 0])


def test_prop_lag_and_no_future_prices_or_outcomes():
    t = np.arange(16)
    base = dict(
        cut=t,
        ready=t + 3,
        midpoint=np.full(16, 0.45),
        sports=np.full(16, 0.6),
        pid=np.array(["p"] * 16),
        stat=np.array(["pts"] * 16),
        y=np.ones(16),
        event=t,
        mu=np.full(16, 10.0),
        sd=np.full(16, 3.0),
        actual=np.full(16, 13),
        width=np.where(t % 4 == 0, 0.1, 0.01),
        age=t,
    )
    delayed = distributed(base, np.where(t % 4 == 0, np.inf, t + 3))
    np.testing.assert_array_equal(delayed[:4], 0)
    assert delayed[4, 0, 0] == pytest.approx(0.55)
    flip = base | dict(y=np.where(t >= 5, 0, 1), actual=np.where(t >= 5, 2, 13), paid=np.zeros(16))
    for method in (fit, split):
        a, _ = method(base)
        b, _ = method(flip)
        for k in a:
            np.testing.assert_array_equal(a[k][:8], b[k][:8])
            assert np.any(a[k][8:] != b[k][8:])


def fake_matches():
    year = np.repeat(np.arange(2022, 2028), 4)
    n = len(year)
    odds = np.tile([2.0, 3.0, 4.0], (n, 1))
    return dict(
        year=year,
        source=np.arange(n) % 2 == 0,
        tip=year * 32000000,
        league=np.repeat("X", n),
        home=np.repeat("a", n),
        away=np.repeat("b", n),
        y=np.arange(n) % 3,
        Avg=odds,
        AvgC=odds[:, ::-1],
        B365=odds[:, ::-1],
        BW=odds,
        PS=odds,
        Max=odds,
        handicap=np.zeros(n),
        sides=odds[:, :2],
        goals=odds[:, 1:],
    )


def test_transfer_excludes_held_out_and_future_labels_from_fit_and_id():
    d = fake_matches()
    v, a = forecast(d)
    assert a["2024"]["training"] == 4 and controls(d, v)["unchanged"] == 8
    assert np.isnan(v["books"][d["source"]]).all()
    alt = dict(d, AvgC=d["AvgC"].copy())
    alt["AvgC"][~d["source"] | (d["year"] >= 2024)] = [1.1, 5.0, 10.0]
    assert source_id(d, 2024) == source_id(alt, 2024)
    assert source_id(d, 2025) != source_id(alt, 2025)
    cut = (d["year"] == 2024) & ~d["source"]
    np.testing.assert_array_equal(v["books"][cut], forecast(alt)[0]["books"][cut])
    with pytest.raises(ValueError, match="overlapping"):
        forecast(dict(d, tip=np.zeros_like(d["tip"])))


def test_price_normalization_and_symmetry():
    v = np.array([[1.7, 3.0, 4.0], [2.0, 2.0, 2.0]])
    for k, p in anchors(v).items():
        np.testing.assert_allclose(p.sum(axis=1), 1, rtol=0, atol=1e-12)
        np.testing.assert_allclose(anchors(v[:, ::-1])[k][:, ::-1], p)
    np.testing.assert_allclose(american(-200, 200), [2 / 3, 1 / 3])
    assert american(None, 120) is None
    assert np.isnan(price(np.array([[2.0, np.nan, 4.0]]))).all()


def test_simulation_uses_one_side_and_reduces_only_winnings():
    odds = np.array([[2.0, 3.0, 5.0], [2.0, 3.0, 5.0], [np.nan, 3.0, 5.0]])
    p = np.array([[0.55, 0.4, 0.05]] * 3)
    stats = simulate(odds, p, np.array([1, 0, 1]), np.array([0, 0, 0]), np.ones((4, 1)))
    assert stats["signals"] == stats["coverage"] == 2
    assert stats["scenarios"]["quoted"]["net"] == 1
    assert stats["scenarios"]["reduced"]["net"] == pytest.approx(0.96)
