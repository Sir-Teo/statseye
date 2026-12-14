import numpy as np
import pytest

from research.winners.archive import at, parse_one
from research.winners.evaluate import expanding, join, models, simulate
from research.winners.strength import exposure, filter_margin
from statseye.learn import ROLE


def bar(t, b=0.4, a=0.42):
    return dict(end_period_ts=t, yes_bid=dict(close=b), yes_ask=dict(close=a))


def test_quote_cutoff_and_observed_invalidation():
    bars = {60: bar(60), 240: bar(240, 0.8, 0.9)}
    np.testing.assert_allclose(at(bars, 180, 50), [0.41, 0.02, 120])
    assert np.isnan(at(bars, 181, 50)).all()
    assert np.isnan(at(bars, 180, 61)).all()
    bars[120] = bar(120, 0, 0.42)
    assert np.isnan(at(bars, 180, 50)[0])
    with pytest.raises(ValueError, match="wrong market"):
        parse_one(dict(ticker="a", cut=180, opened=50), dict(ticker="b", candlesticks=[]))


def test_exposure_respects_team_minutes_and_out():
    x = np.zeros((5, len(ROLE)))
    x[:, ROLE.index("home")] = [1, 1, 1, 0, 0]
    x[:, ROLE.index("out")] = [0, 1, 0, 0, 1]
    x[:, ROLE.index("fraction")] = 1
    x[:, ROLE.index("role_min")] = 10
    w = exposure(x, np.array([0, 0, 0, 0, 1]), np.array([30, 30, np.nan, 15, 25]))
    np.testing.assert_allclose(w, [3.75, 0, 1.25, -5, 0])


def test_delayed_filter_invariant_to_unreleased_labels():
    cut = np.array([0, 10, 10, 20, 30])
    ready = np.array([10, 30, 30, 40, 50])
    design = ([(np.array([0, 1]), np.array([1.0, -1.0]))] * 5, 2, 2)

    def run(target):
        return filter_margin(cut, ready, target, np.zeros(5), design, 13)

    a = run([10, 0, 0, 0, 0])
    b = run([10, -20, 4, 1, 10])
    np.testing.assert_array_equal(a[:4], b[:4])
    assert a[0] == 0 and a[1] == a[2] > 0 and a[-1] > b[-1]


def test_no_simultaneous_label_leakage():
    cut = np.array([0.0, 10.0, 10.0, 20.0, 30.0])
    ready = np.array([20, 15, 30, 40, 50])

    def run(y):
        return expanding(cut, ready, np.array(y), np.full(5, 0.5), np.ones((5, 1)), warmup=1)

    a = run([1, 1, 1, 0, 1])
    b = run([1, 1, 0, 1, 0])
    assert np.isnan(a[:3]).all() and a[3] == b[3] == 0.58
    assert a[-1] > b[-1]


def test_later_price_changes_cannot_affect_live_forecasts():
    n = 115
    lead = np.full((n, 4, 3), 0.50)
    t = np.arange(n) * 3600
    d = dict(lead=lead, cut=t, ready=t + 1, y=np.ones(n))
    p = {
        k: np.full(n, 0.65)
        for k in (
            "W1",
            "combined",
            "result_filter",
            "prices",
            "combined_prices",
            "spread_filter",
            "spread_ridge",
            "ensemble",
        )
    }
    before = models(d, p)
    lead[:, 3, 0] = 0.99
    d["y"][-1] = 0
    after = models(d, p)
    for k in before:
        np.testing.assert_array_equal(before[k], after[k])
    assert np.isnan(before["aux"][:100]).all() and np.isfinite(before["aux"][100])


def test_alignment_and_settlement_guards():
    g = dict(
        event=np.array(["a"]),
        cut=np.array([10]),
        year=np.array([2026]),
        margin=np.array([3]),
        ready=np.array([40]),
    )
    f = dict(event=g["event"], model=np.array([0]))
    r = dict(
        event=g["event"],
        cut=g["cut"],
        year=g["year"],
        lead=np.ones((1, 4, 3)),
        opened=np.array([1]),
        paid=np.array([1]),
    )
    assert join(r, g, f)[1]["model"][0] == 0.5
    with pytest.raises(ValueError, match="settlement"):
        join(dict(r, paid=np.array([0])), g, f)
    with pytest.raises(ValueError, match="time"):
        join(dict(r, cut=np.array([11])), g, f)


def test_delayed_no_limit_and_quote_expiry():
    lead = np.zeros((1, 4, 3))
    lead[0, 2] = [0.6, 0.02, 0]
    prices = np.full((1, 5, 2), np.nan)
    prices[0, 2] = [0.55, 0.46]
    d = dict(
        lead=lead,
        cut=np.array([100]),
        event=np.array(["a"]),
        paid=np.array([0]),
        prices=prices,
        seen=np.array([[False, False, True, False, False]]),
    )
    r = simulate(d, {"test": np.array([0.2])}, np.array([True]))
    assert r["exact"]["test"]["100/1"]["matched"] == 0
    assert r["carry"]["test"]["100/1"]["net"] == pytest.approx(0.57)
    assert r["carry"]["test"]["100/5"]["worse"] == 1


def test_rolling_fit_forgets_expired_and_future_targets():
    from research.winners.robustness import rolling

    cut = np.arange(6) * 10
    ready = cut + 10
    x = np.ones((6, 1))
    y = np.array([10.0, 20.0, 30.0, 40.0, 50.0, 1000.0])[:, None]
    p = rolling(x, y, cut, ready, window=2, warmup=2)
    np.testing.assert_allclose(p, [np.nan, np.nan, 15.0, 25.0, 35.0, 45.0])
