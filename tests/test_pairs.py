import numpy as np
import pytest

from statseye_lab.efficiency import workload_joint
from statseye_lab.pairs import paired_joint


def test_endpoints_and_odd_trial():
    p = np.eye(4)
    rates = np.full(p.shape, 0.5)
    low = paired_joint(p, rates, -1).sum(1)
    high = paired_joint(p, rates, 1).sum(1)
    np.testing.assert_array_equal(low[2], [0, 1, 0, 0])
    np.testing.assert_array_equal(low[3], [0, 0.5, 0.5, 0])
    np.testing.assert_array_equal(high[2], [0.5, 0, 0.5, 0])
    np.testing.assert_array_equal(high[3], [0.25, 0.25, 0.25, 0.25])


def test_mean_variance_and_support():
    rng = np.random.default_rng(911)
    p = rng.dirichlet(np.ones(15), 20)
    r = rng.uniform(size=p.shape)
    r[0] = 0
    r[1] = 1
    grid = np.arange(p.shape[1])
    for g in (-1, -0.7, 0, 0.9, 1):
        joint = paired_joint(p, r, g)
        assert np.all(joint >= 0) and not np.triu(joint, 1).any()
        np.testing.assert_allclose(joint.sum(2), p, atol=1e-14)
        mean = grid * r
        np.testing.assert_allclose(joint @ grid, p * mean, atol=1e-14)
        delta = g * (r * (1 - r) if g >= 0 else np.minimum(r, 1 - r) ** 2)
        variance = mean * (1 - r) + 2 * (grid // 2) * delta
        np.testing.assert_allclose(joint @ (grid**2), p * (variance + mean**2), atol=1e-14)
        if not g:
            np.testing.assert_allclose(joint, workload_joint(p, r), atol=1e-14)


@pytest.mark.parametrize("bad", [True, None, 1.01, -2, np.nan, []])
def test_invalid_dependence(bad):
    with pytest.raises(ValueError):
        paired_joint([[0.5, 0.5]], [[0.2, 0.3]], bad)


def test_invalid_curves():
    for r in ([[0, 2]], [[0]], [[0, np.nan]]):
        with pytest.raises(ValueError):
            paired_joint([[0.5, 0.5]], r, 0)
