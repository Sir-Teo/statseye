import numpy as np
import pytest

from research.field.checkpoints import fit_checkpoints, game_weights
from statseye.offset import OddsUpdate


def test_duplicates_have_one_game_of_influence():
    x = np.array([[1, 0], [1, -1], [1, 4], [1, 1]], float)
    y = np.array([1, 1, 0, 0.5])
    keys = np.array(["x", "x", "y", "z"])
    prior = np.array([0.2, 0.1, 0.9, 0.4])
    w = game_weights(keys)
    np.testing.assert_array_equal(w, [0.5, 0.5, 1, 1])
    model = fit_checkpoints(x, y, keys, prior=prior)
    grad = x.T @ (w * (model.predict(prior, x) - y)) + 2 * np.asarray(model.slopes)
    np.testing.assert_allclose(grad, 0, atol=2e-7)
    take = [3, 1, 0, 2, 1, 0]
    doubled = fit_checkpoints(x[take], y[take], keys[take], prior=prior[take], initial=[0.1, -0.1])
    np.testing.assert_allclose(model.slopes, doubled.slopes, atol=1e-7)


def test_binary_agrees_with_unweighted_solver():
    rng = np.random.default_rng(3)
    x = rng.normal(size=(130, 5))
    prior = rng.uniform(0.001, 0.999, len(x))
    y = rng.integers(0, 2, len(x))
    ref = OddsUpdate.fit(prior, x, y, penalty=2, limit=30)
    fit = fit_checkpoints(x, y, np.arange(len(x)), prior=prior)
    np.testing.assert_allclose(fit.slopes, ref.slopes, atol=1e-7)
    assert fit_checkpoints([[0], [0]], [0.5, 0.5], [1, 2]).slopes == (0.0,)


@pytest.mark.parametrize(
    "override",
    [
        dict(groups=[1, 1]),
        dict(groups=["", "x"]),
        dict(groups=[np.nan, 1]),
        dict(groups=[1]),
        dict(prior=[0, 1]),
        dict(prior=[0.5]),
        dict(target=[1.1, 0]),
        dict(target=[1, np.nan]),
        dict(initial=[1, 2]),
        dict(penalty=0),
        dict(limit=-1),
        dict(features=[[1], [np.inf]]),
    ],
)
def test_rejects_invalid_rows(override):
    with pytest.raises(ValueError):
        fit_checkpoints(**(dict(features=[[1], [2]], target=[1, 0], groups=[1, 2]) | override))
