import numpy as np
import pytest

from research.signals.execution import first, simulate
from research.signals.expanded import batches, extract
from research.signals.panel import features, pressure
from research.signals.payout import fit, paired
from research.signals.timing import schedule


def test_orientation_trade_price_and_pressure():
    r = dict(
        id="a", cut=0, at=60, taker="no", size=2, yes=0.25, legs=[("left", True), ("right", False)]
    )
    group = pressure([r], {"a": {"information": 0.15}})
    np.testing.assert_allclose(group[0, "left"][0], [-1, -np.log(3), -0.25, 0.1])
    np.testing.assert_allclose(group[0, "right"][0], -np.array(group[0, "left"][0]))
    assert np.isnan(pressure([r], {})[0, "left"][0][-1])
    for rows in ([r, r], [dict(r, at=0)], [dict(r, at=61)], [dict(r, taker="")]):
        with pytest.raises(ValueError):
            pressure(rows, {})


def test_future_does_not_change_delayed_inputs():
    bars = np.zeros((2, 8, 5))
    bars[:] = [0.51, 0.50, 0.5, 2, 1]
    bars[0, -1, :2] = np.nan
    d = dict(
        bars=bars,
        stat=np.array(["pts", "reb"]),
        signals=np.ones((2, 3)),
        gap=np.ones(2),
        future=np.ones((2, 5, 2)),
    )
    q, _ = features(d, 0)
    np.testing.assert_array_equal(q["stat"], ["reb"])
    _, a = features(d, 1)
    d["future"][:] = np.nan
    bars[:, -1, :2] = [0.65, 0.36]
    _, b = features(d, 1)
    for k, v in a.items():
        np.testing.assert_array_equal(v, b[k])
    with pytest.raises(ValueError):
        features(d, -1)


def test_fit_uses_results_once_and_waits():
    d = dict(
        cut=np.array([1, 1, 3, 4]),
        ready=np.array([4, 3, 6, 6]),
        paid=np.array([0, 1, 1, 0]),
        trade=np.full(4, 0.3),
        information=np.full(4, 0.5),
    )
    a, w = fit(d)
    np.testing.assert_allclose(w, [0, 0, 0.14 / 1.04, 0.08 / 1.08])
    b, _ = fit(dict(d, paid=np.ones(4)))
    assert a["convex"][-1] != b["convex"][-1]
    for k, v in a.items():
        np.testing.assert_array_equal(v[:3], b[k][:3])


def test_paired_counts_no_missing_imputation():
    dates = ["1", "1", "2"]
    loss = dict(a=np.array([1, np.nan, 2]), b=np.array([2, np.nan, 3]))
    pair = paired(dates, loss, [("a", "b")], 1)["a_vs_b"]
    assert pair == dict(n=2, dates=2, delta=-1, interval=[-1, -1])
    with pytest.raises(ValueError, match="unpaired"):
        paired(dates, dict(loss, b=np.ones(3)), [("a", "b")], 1)


def bar(t, ask=0.51):
    return dict(
        end_period_ts=t,
        yes_bid=dict(close=0.5, low=0.49),
        yes_ask=dict(close=ask, high=0.55),
        volume_fp=3,
    )


def test_latest_seen_quote_staleness_and_path():
    price, age, path, worst, seen, volume = extract(180, [bar(240), bar(60)])
    np.testing.assert_allclose(price, [0.51, 0.5])
    assert age == 2 and seen.sum() == 1 and volume[0] == 3
    assert np.isnan(path[1:]).all() and worst[0, 0] == 0.55
    for rows in ([bar(0)], [bar(60), bar(180, 1)], [bar(60)] * 2, [bar(61)], [bar(60), bar(540)]):
        with pytest.raises(ValueError):
            extract(180, rows)


def test_batch_key_validation():
    class Missing:
        def read(self, *args, **kwargs):
            return {"markets": []}

    with pytest.raises(ValueError, match="coverage"):
        list(batches(dict(ticker=["a"], cut=[1]), Missing()))
    with pytest.raises(ValueError, match="duplicate"):
        list(batches(dict(ticker=["a", "a"], cut=[1, 2]), Missing()))


def test_hold_limit_no_replacement_or_fill_on_missing():
    d = dict(
        cut=np.array([3, 2, 1, 4]),
        ticker=np.array(["a", "a", "a", "b"]),
        tight=np.array([True, True, False, True]),
    )
    np.testing.assert_array_equal(first(d), [1, 3])
    ask = np.array([[0.51, 0.50]] * 4)
    p = np.array([0.7, 0.2, 0.50, 0.7])
    wait = schedule(p, ask, np.full(4, 0.505), np.array([0.4, 0.6, 0.4, 0.6]))
    np.testing.assert_array_equal(wait, [True, True, False, False])
    future = np.repeat(ask[:, None], 5, axis=1)
    future[1, 0, 1] = 0.51
    future[3, 0] = np.nan
    d.update(
        ask=ask,
        paid=np.array([1, 0, 0, 1]),
        future=future,
        volume=np.zeros((4, 5)),
        worst=future + 0.01,
        later=np.zeros(4, bool),
    )
    paths = {k: v for k, v, _ in simulate(d, p)}
    np.testing.assert_allclose(paths["1/exact"], [0.47, 0, 0, 0])
    np.testing.assert_allclose(paths["3/exact"], [0.47, 0.48, 0, 0.47])
    assert not paths["1/worst"].any() and not paths["1/volume"].any()


def test_reissue_rejects_missing_and_never_uses_fifth_minute_as_input():
    from research.signals.duration import reissue

    n = 5
    f = np.tile([0.51, 0.50], (n, 5, 1))
    f[1, 0] = np.nan
    d = dict(
        cut=np.arange(n) * 600 + 100,
        midpoint=np.full(n, 0.52),
        age=np.arange(n) % 3,
        stat=np.repeat("pts", n),
        sports=np.full(n, 0.7),
        future=f,
    )
    q, p, _ = reissue(d, 1)
    assert len(q["age"]) == 4
    f[-2:, 4] = [0.91, 0.10]
    _, s, _ = reissue(d, 1)
    for k in p:
        np.testing.assert_array_equal(s[k][:-1], p[k][:-1])
    assert s["sports"][-1] != p["sports"][-1]


def test_cross_sport_probabilities_reverse_and_preserve_draw():
    from research.signals.cross import apply, lean

    for p in (
        np.array([[0.01, 0.99], [0.5, 0.5]]),
        np.array([[0.01, 0.8, 0.19], [0.5, 0.49, 0.01]]),
    ):
        shift = np.array([0.08, -0.08])
        q = apply(p, shift)
        np.testing.assert_allclose(q, apply(p[:, ::-1], -shift)[:, ::-1])
        np.testing.assert_array_equal(p[:, 1:-1], q[:, 1:-1])
        np.testing.assert_allclose(lean(q) - lean(p), np.clip(shift, -p[:, -1], p[:, 0]))
        assert (q >= 0).all()


def test_new_competition_uses_only_released_closes():
    from research.signals.challenge import football

    d = dict(
        tip=[0, 100, 100000],
        home=["a"] * 3,
        away=["b"] * 3,
        year=[2025] * 3,
        y=[2, 0, 2],
        close=np.array([[0.2, 0.2, 0.6]] * 3),
    )
    a = football(d, "new")
    d["close"][0] = d["close"][0, ::-1]
    b = football(d, "new")
    np.testing.assert_array_equal(a[:2], b[:2])
    assert (a[2] != b[2]).any()


def test_held_out_player_cannot_reenter_via_sibling_contract():
    from research.signals.increment import novel

    d = dict(event=["a", "a", "b", "a"], pid=[1, 1, 1, 2], outside=[False, True, True, True])
    np.testing.assert_array_equal(novel(d), [False, False, True, True])


def test_adverse_price_keeps_original_side():
    from research.signals.challenge import fill

    p = np.tile([0.5, 0.3, 0.2], (3, 1))
    odds = np.array([[2.2, 3.0, 4.0], [2.2, 3.0, 4.0], [2.0, 3.0, 4.0]])
    pnl = fill(p, odds, np.array([0, 1, 1]), 0.02)
    np.testing.assert_allclose(pnl, [1.2 * 0.98 * 0.98, -1, np.nan])


def test_excluded_division_cannot_train_its_own_correction():
    from research.signals.embargo import exclude

    d = dict(
        league=np.array(["a", "b", "a", "b"]),
        tip=np.arange(4) * 864000,
        rating=np.tile([0.2, 0.2, 0.6], (4, 1)),
        market=np.tile([0.4, 0.2, 0.4], (4, 1)),
        provider=np.tile([0.4, 0.2, 0.4], (4, 1)),
        close=np.tile([0.3, 0.2, 0.5], (4, 1)),
    )
    first = exclude(d, 7)
    d["close"][::2] = [0.6, 0.2, 0.2]
    second = exclude(d, 7)
    np.testing.assert_array_equal(first[::2], second[::2])
    assert (first[1::2] != second[1::2]).any()
