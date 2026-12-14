import numpy as np
import pytest

from research.dispersion import calibration as cal
from research.dispersion.evaluate import passed
from research.dispersion.market import eligible
from research.dispersion.risk import memory, target
from research.dispersion.stress import settled

WEEK = 604800
START = 1768176000


def test_collapse_matches_threshold_rows():
    f = np.array([[0.1, 0.6, 0.7], [0.3, 0.4, 0.9], [0, 0.2, 1], [0.3, 0.5, 0.6]])
    y = np.array([0, 2, 7, 1])
    z = np.column_stack((np.ones(4), [0, 1, 2, 3], [-1, 1, 1, -1]))
    g, h = cal.moments(f, y)
    update = cal.Update(3)
    for i in (slice(0, 1), slice(1, None)):
        update.add(z[i], g[i], h[i])
    direct = (cal.directions(f)[..., None] * z[:, None, None, :]).reshape(-1, 9)
    rhs = ((y[:, None] <= np.arange(3)) - f).ravel()
    np.testing.assert_allclose(update.gram, direct.T @ direct, atol=1e-14)
    np.testing.assert_allclose(update.rhs, direct.T @ rhs, atol=1e-14)
    for columns, axes in (([0, 2], (0, 1, 2)), ([0, 1, 2], (1,))):
        ix = np.add.outer(np.array(axes) * 3, columns).ravel()
        a = direct[:, ix]
        reg = np.where(ix % 3 == 0, 1000, 6000) * np.maximum(np.diag(a.T @ a) / 4, 1e-8)
        reference = np.linalg.solve(a.T @ a + np.diag(reg), a.T @ rhs)
        np.testing.assert_allclose(update.fit(columns, axes).T.ravel(), reference, atol=1e-14)


def test_extreme_adjustments_are_valid_and_bounded():
    f = np.array([[0, 0.2, 0.22, 0.44, 0.56, 1], [0, 0.1, 0.35, 0.65, 0.9, 1]])
    p = cal.apply(f, np.array([[0, -50, 20], [60, 0, -20]], float))
    assert p.min() >= 0
    np.testing.assert_allclose(p.sum(axis=1), 1)
    assert np.max(np.abs(p.cumsum(1)[:, :-1] - f)) <= 0.08 + 1e-10
    np.testing.assert_allclose(p[:, [0, -1]], 0)
    zero = cal.apply(f, np.zeros((2, 3)))
    np.testing.assert_allclose(zero.cumsum(1)[:, :-1], f)


def test_inputs_must_be_counts_and_cdfs():
    for f, y in [
        ([0.9, 0.2], 1),
        ([-0.1, 0.5], 2),
        ([0.1, 1.01], 3),
        ([0, 0.1], 0.5),
        ([0, 1], -2),
    ]:
        with pytest.raises(ValueError):
            cal.moments(np.array([f]), np.array([y]))


def test_simultaneous_forecasts_and_monday_release():
    cut = START + np.array([0, 1, WEEK + 10, WEEK + 10, 2 * WEEK, 3 * WEEK])
    ready = START + np.array([WEEK, WEEK + 1, 2 * WEEK, 2 * WEEK, 3 * WEEK, 4 * WEEK])
    x = np.ones((6, 1))
    specs = {"test": ([0], (0, 1, 2))}

    def predict(y):
        g, h = cal.moments(np.tile([0.2, 0.7], (6, 1)), np.array(y))
        return cal.weekly(cut, ready, x, g, h, specs, minimum=1)

    a, log = predict([2, 1, 2, 0, 1, 1])
    b, _ = predict([2, 2, 0, 0, 1, 1])
    assert [r["train"] for r in log] == [0, 1, 4, 5]
    np.testing.assert_array_equal(a["test"][:4], b["test"][:4])
    np.testing.assert_array_equal(a["test"][2], a["test"][3])
    assert not np.array_equal(a["test"][4], b["test"][4])
    ready[0] = cut[0]
    with pytest.raises(ValueError):
        predict([2, 1, 2, 0, 1, 1])


def test_memory_observes_release_no_dnp_and_reset():
    cut = np.array([0, 10, 20, 30, 40, 100 * 86400])
    d = dict(
        pid=np.array(["p"] * 6), cut=cut, ready=cut + 15, y=np.array([[1], [0], [1], [1], [1], [1]])
    )
    m = memory(d, np.arange(1, 7)[:, None])
    np.testing.assert_allclose(m[:4, 0], [0, 0, 0.2, 0.2])
    assert m[4, 0] == pytest.approx(0.76)
    assert m[-1, 0] == 0
    assert not memory(d, np.ones((6, 1)), lag=50).any()


def test_minute_tail_inclusive():
    d = dict(y=np.array([[12], [28], [19.5]]), mu=np.full((3, 1), 20))
    np.testing.assert_array_equal(target(d), np.array([[8, 1, 0], [8, 0, 1], [0.5, 0, 0]]))


def test_decompose_selection_vs_fee_on_existing_trades():
    q = np.array([0.54, 0.529, 0.1, 0.55])
    asks = np.array([[0.50, 0.51]] * 4)
    prices = np.array([[0.49, 0.52], [0.50, 0.51], [0.49, 0.52], [np.nan, np.nan]])
    stats = settled(
        q, asks, np.array(["a", "b", "b", "a"]), np.ones(4), np.array([1.0, 0.0, 1.0, 0.0]), prices
    )
    low, high = stats["10000"], stats["100"]
    assert high["matched"] == 1 and low["added"] == 1
    assert low["fixed_signal_net"] > high["net"] and low["added_net"] < 0
    assert low["net"] == pytest.approx(low["fixed_signal_net"] + low["added_net"])


def test_no_promotion_on_marginal_results():
    def pair(delta):
        return dict(vs_W12=dict(pairs=dict(full=dict(delta=delta, simultaneous=[-0.002, -0.0001]))))

    cases = {k: pair(-0.0011) for k in ("primary", "prior", "later", "partial")}
    assert passed(cases, "full")
    for k, delta in (("primary", -0.00099), ("later", 0.0001), ("partial", 0.0011)):
        assert not passed({**cases, k: pair(delta)}, "full")
    table = {k: dict(net=0.5, game_interval=[0.01, 0.1], without_best=0.1) for k in range(6)}
    assert eligible(table)
    table[1]["without_best"] = -0.1
    assert not eligible(table)
