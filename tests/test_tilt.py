import numpy as np
import pytest

from research.pairs.count_tilt import CountTilt


def test_tilt_and_sparse_tails():
    p = np.array([[0.1, 0.2, 0.7], [0, 1, 0], [1, 0, 1e-300]])
    np.testing.assert_array_equal(CountTilt().apply(p), p)
    new = CountTilt(0.75, 0.25).apply(p)
    assert new[0, 2] > p[0, 2]
    np.testing.assert_allclose(new.sum(1), 1)
    np.testing.assert_array_equal(new > 0, p > 0)
    model = CountTilt.fit(p, np.array([1, 1, 2]), initial=CountTilt(0.75, 0.25))
    assert model.power < 0 and np.isfinite(model.apply(p)).all()


def test_likelihood_and_bounds():
    p = np.tile([0.2, 0.6, 0.2], (100, 1))
    y = np.full(100, 2)
    model = CountTilt.fit(p, y, penalty=0.1)
    assert model.location == 1 and model.power == -0.75
    assert CountTilt.fit(p, y, location=False).location == 0
    assert CountTilt.fit(p[:0], y[:0], initial=model) == CountTilt()
    y[50:] = 1
    fitted = CountTilt.fit(p, y)
    other = CountTilt.fit(p, y, initial=CountTilt(0.7, 0.9))
    np.testing.assert_allclose(fitted.apply(p), other.apply(p), atol=1e-9)

    def objective(theta):
        return -np.log(theta.apply(p)[np.arange(len(y)), y]).sum() + 50 * (
            theta.power**2 + theta.location**2
        )

    for a in np.linspace(-0.75, 0.75, 9):
        for b in np.linspace(-1, 1, 11):
            assert objective(fitted) <= objective(CountTilt(a, b)) + 1e-10


def test_bad_inputs():
    for y in ([-1], [2], [1], [0.5], [True], [0, 0]):
        with pytest.raises(ValueError):
            CountTilt.fit([[1, 0]], y)
    for kwargs in (dict(penalty=0), dict(penalty=np.inf), dict(location=2), dict(initial=3)):
        with pytest.raises(ValueError):
            CountTilt.fit([[1, 0]], [0], **kwargs)
    with pytest.raises(ValueError):
        CountTilt(np.nan)
