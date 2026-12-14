import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.calibration import RankCalibration


def test_identity_then_fractional_update():
    model = RankCalibration(2, prior=2)
    p = np.array([[0.25, 0.5, 0.25]])
    assert np.array_equal(model.apply(p), p)
    model.learn(p, [1])
    np.testing.assert_allclose(model.weights, [1, 1])
    model.learn(p, [0])
    np.testing.assert_allclose(model.weights, [1.25, 0.75])
    np.testing.assert_allclose(model.apply(p), [[0.3125, 0.5, 0.1875]])


def test_batch_matches_sequential_and_mirrors():
    rng = np.random.default_rng(64)
    p = rng.dirichlet(np.ones(21), size=300)
    y = rng.integers(0, 21, size=300)
    a, b, c = RankCalibration(), RankCalibration(), RankCalibration()
    a.learn(p, y)
    for i in range(len(p)):
        b.learn(p[i : i + 1], y[i : i + 1])
    c.learn(p[:, ::-1], 20 - y)
    q = a.apply(p)
    np.testing.assert_allclose(q, b.apply(p))
    np.testing.assert_allclose(q, c.apply(p[:, ::-1])[:, ::-1])
    np.testing.assert_allclose(q.sum(1), 1)
    assert (q > 0).all()


def test_tails_and_impossible_outcomes():
    model = RankCalibration(2, prior=2)
    model.learn([[0.5, 0.5]], [1])
    p = np.array([[1e-55, 0.25, 0, 0.75, 1e-50]])
    q = model.apply(p)
    np.testing.assert_allclose(q[0, [0, 4]] / p[0, [0, 4]], model.weights)
    assert q[0, 2] == 0
    with pytest.raises(ValueError):
        model.learn(p, [2])


@pytest.mark.parametrize(
    "p", [[1.0], [[1]], [[0, 0]], [[2, -1]], [[0.2, 0.2]], [[float("nan"), 1]]]
)
def test_bad_probability_vectors(p):
    with pytest.raises(ValueError):
        RankCalibration().apply(p)


@pytest.mark.parametrize("outcome", [[0.1], [True], [-1], [2], [1, 1]])
def test_invalid_outcome_leaves_state_unchanged(outcome):
    model = RankCalibration()
    with pytest.raises(ValueError):
        model.learn([[0.5, 0.5]], outcome)
    np.testing.assert_array_equal(model.weights, 1)
