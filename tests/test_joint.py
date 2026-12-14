import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.joint import JointScore, ScoreGrid


@pytest.mark.parametrize(("b", "t"), [(1, 1), (2, 5), (3, 6), (6, 6), (10, 13)])
def test_all_pairs_against_brute_force(b, t):
    grid = ScoreGrid(b, t)
    p = np.arange(2 * b + 1, dtype=float)
    p /= p.sum()
    mu = np.linspace(0, t, len(p))
    q = grid.normal(p, mu, 2)
    ref = np.zeros((t + 1, t + 1))
    h, a = np.indices(ref.shape)
    for m in range(-b, b + 1):
        mask = ((h - a) == m) & (h + a <= t)
        vals = np.exp(-0.5 * ((h + a - mu[m + b]) / 2) ** 2)
        ref[mask] = p[m + b] * vals[mask] / vals[mask].sum()
    for x in range(t + 1):
        for y in range(t + 1):
            assert q.exact(x, y) == pytest.approx(ref[x, y], abs=1e-13)
    np.testing.assert_allclose(q.pmf("margin"), p)
    np.testing.assert_allclose(q.pmf("home"), ref.sum(1)[: grid.side_bound + 1])
    np.testing.assert_allclose(q.pmf("away"), ref.sum(0)[: grid.side_bound + 1])
    np.testing.assert_allclose(
        q.pmf("total"), np.bincount((h + a).ravel(), weights=ref.ravel())[: t + 1]
    )
    assert q.probability(lambda x, y: (x > y) & (x + y > 2)) == pytest.approx(
        ref[(h > a) & (h + a > 2)].sum()
    )


def test_tilt_preserves_draw_exclusion_and_odds():
    grid = ScoreGrid(2, 9)
    p = [0.1, 0.2, 0, 0.3, 0.4]
    base = grid.normal(p, 4, 2)
    weights = np.array([1, 1, 1, 2, 1, 1])
    f = base.tilt_scores(weights)
    np.testing.assert_allclose(f.pmf("margin"), p)
    assert f.probability(lambda h, a: h == a) == 0
    assert f.exact(3, 2) / f.exact(2, 1) == pytest.approx(2 * base.exact(3, 2) / base.exact(2, 1))
    assert f.probability(lambda h, a: h > a) == pytest.approx(0.7)
    with pytest.raises(ValueError):
        base.tilt_scores(np.zeros_like(weights))


def test_bad_inputs_and_immutability():
    g = ScoreGrid(1, 3)
    for p, mu, sd in [
        ([1, 1, 1], 3, 2),
        ([0, 1, 0], float("nan"), 2),
        ([0, 1, 0], 3, 0),
        ([1], 2, 2),
    ]:
        with pytest.raises(ValueError):
            g.normal(p, mu, sd)
    q = g.normal([0, 1, 0], 2, 2)
    with pytest.raises(ValueError):
        q.mass[1, 1] = 0
    with pytest.raises(ValueError):
        q.exact(0.5, 1)
    with pytest.raises(ValueError):
        q.probability(lambda x, y: x + y)
    with pytest.raises(ValueError):
        JointScore(g, np.zeros_like(q.mass))


def test_product_and_reconciliation():
    grid = ScoreGrid(2, 4)
    p = np.array([0.6, 0.3, 0.1])
    f = grid.product(p, p)
    np.testing.assert_allclose(f.pmf("home")[:3], p)
    assert f.exact(0, 1) == pytest.approx(0.18)
    q = f.with_margin([0, 0, 1, 0, 0])
    assert q.exact(1, 1) == pytest.approx(0.09 / (0.36 + 0.09 + 0.01))
    with pytest.raises(ValueError):
        q.with_margin(f.pmf("margin"))
    with pytest.raises(ValueError):
        grid.product([1.1, -0.1], p)
    with pytest.raises(ValueError):
        grid.product([0, 0, 0, 1], [1])


def test_conditional_mixture():
    grid = ScoreGrid(2, 6)
    p = [0.1, 0.15, 0.5, 0.15, 0.1]
    a = grid.normal(p, 2, 1)
    b = grid.normal(p, 5, 1)
    f = a.mix(b, [0, 0, 1, 0, 0])
    assert f.exact(1, 1) == pytest.approx(b.exact(1, 1))
    assert f.exact(1, 2) == pytest.approx(a.exact(1, 2))
    np.testing.assert_allclose(f.pmf("margin"), p)
    with pytest.raises(ValueError):
        a.mix(b.with_margin([0, 0, 1, 0, 0]), 0.5)
    with pytest.raises(ValueError):
        a.mix(b, -0.01)
