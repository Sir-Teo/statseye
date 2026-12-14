import numpy as np
import pytest

from statseye.offset import OddsUpdate


def test_stationary_fit_with_fixed_offset_and_permuted_training_rows():
    rng = np.random.default_rng(87)
    x = rng.normal(size=(350, 5))
    p = rng.uniform(0.001, 0.999, len(x))
    y = (rng.random(len(x)) < p).astype(float)
    model = OddsUpdate.fit(p, x, y, penalty=2.5, limit=100)
    gradient = x.T @ (model.predict(p, x) - y) + 2.5 * np.asarray(model.slopes)
    np.testing.assert_allclose(gradient, 0, atol=1e-6)
    other = OddsUpdate.fit(p[::-1], x[::-1], y[::-1], penalty=2.5, limit=100)
    np.testing.assert_allclose(model.slopes, other.slopes, atol=1e-10)


def test_empty_and_separated_history_and_clip():
    m = OddsUpdate.fit([], np.empty((0, 2)), [])
    assert m.predict([0.72], [[1, 10]])[0] == 0.72
    assert OddsUpdate.fit([0.1] * 20, [[1]] * 20, [1] * 20).slopes[0] > 0
    model = OddsUpdate((2.0,), limit=0.5)
    np.testing.assert_allclose(
        model.predict([0.5, 0.5], [[4], [-4]]), 1 / (1 + np.exp([-0.5, 0.5]))
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(prior=[0]),
        dict(prior=[1]),
        dict(observed=[0.2]),
        dict(observed=[np.nan]),
        dict(features=[[np.inf]]),
        dict(prior=[0.5, 0.6]),
        dict(penalty=0),
        dict(limit=np.nan),
    ],
)
def test_bad_inputs(bad):
    with pytest.raises(ValueError):
        OddsUpdate.fit(**(dict(prior=[0.3], features=[[1]], observed=[1]) | bad))


def test_invalid_export():
    with pytest.raises(ValueError):
        OddsUpdate((np.nan,))
    with pytest.raises(ValueError):
        OddsUpdate((1, 2)).predict([0.5], [[1]])
