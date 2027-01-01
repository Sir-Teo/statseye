import numpy as np
import pytest

from statseye_lab.choice import ConditionalChoice


def test_unit_mass_offsets_and_singletons():
    model = ConditionalChoice((0.0,))
    z = model.log_probabilities(
        [2, 1, 3], np.ones((6, 1)), offset=np.log([3.0, 2.0, 0.1, 1.0, 2.0, 3.0])
    )
    np.testing.assert_allclose(np.exp(z), [0.6, 0.4, 1.0, 1 / 6, 2 / 6, 0.5])


def test_conditional_logit_optimum_with_soft_labels():
    rng = np.random.default_rng(285)
    sizes = rng.integers(1, 11, size=100)
    x = rng.normal(size=(sizes.sum(), 4))
    offset = rng.normal(size=len(x))
    y = np.concatenate([rng.dirichlet(np.ones(n)) for n in sizes])
    model = ConditionalChoice.fit(sizes, x, y, offset=offset, penalty=5.0)
    z = model.log_probabilities(sizes, x, offset=offset)
    np.testing.assert_allclose(x.T @ (np.exp(z) - y) + 5 * np.array(model.slopes), 0.0, atol=2e-6)
    shift = rng.normal(size=(len(sizes), 4))
    other = ConditionalChoice.fit(
        sizes, x + np.repeat(shift, sizes, axis=0), y, offset=offset, penalty=5.0
    )
    np.testing.assert_allclose(model.slopes, other.slopes, atol=1e-9)


def test_perfect_separation_and_log_domain():
    model = ConditionalChoice.fit([2] * 100, [[0], [1]] * 100, [0, 1] * 100)
    assert model.slopes[0] > 0
    z = ConditionalChoice((1.0,)).log_probabilities([2], [[1000], [-1000]])
    np.testing.assert_array_equal(z, [0.0, -2000.0])


@pytest.mark.parametrize(
    "bad",
    [
        dict(sizes=[]),
        dict(sizes=[2.0]),
        dict(sizes=[3]),
        dict(sizes=[0, 2]),
        dict(features=[[np.inf], [0]]),
        dict(features=[[0]]),
        dict(offset=[1]),
        dict(offset=[1, np.nan]),
        dict(target=[1.0, 1.0]),
        dict(target=[-1.0, 2.0]),
        dict(target=[0.0]),
        dict(penalty=0.0),
        dict(penalty=np.inf),
    ],
)
def test_invalid_fit(bad):
    args = dict(sizes=[2], features=[[1.0], [0.0]], target=[1.0, 0.0])
    with pytest.raises(ValueError):
        ConditionalChoice.fit(**dict(args, **bad))


def test_invalid_model():
    for slopes in ([], [np.nan], [[1]]):
        with pytest.raises(ValueError):
            ConditionalChoice(slopes)
    with pytest.raises(ValueError):
        ConditionalChoice((1.0,)).log_probabilities([1], [[0, 1]])
