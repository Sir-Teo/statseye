from itertools import product

import numpy as np
import pytest

from statseye_lab.orderstats import couple, fit_strength, likelihood_ratios, order_laws, superiority


@pytest.mark.parametrize("draws", [2, 3, 4, 5])
def test_ranks_against_enumeration(draws):
    p = np.array([0.2, 0.3, 0.5])
    expected = np.zeros((draws, 3))
    for x in product(range(3), repeat=draws):
        expected[np.arange(draws), sorted(x)] += p[list(x)].prod()
    np.testing.assert_allclose(order_laws([p], draws)[0], expected, atol=1e-14)


def test_discrete_margins_and_tail():
    p = np.array([[1, 0, 0, 0], [0.01, 0.39, 0.6, 0], [0, 0, 1, 1e-90]])
    a = order_laws(p, 32)
    b = order_laws(p[:, ::-1], 32)
    np.testing.assert_allclose(a.mean(1), p, atol=0, rtol=2e-12)
    s = np.array([1, -1, 0.25])
    law = couple(a, b, s)
    np.testing.assert_allclose(law.sum(2), p, atol=1e-13)
    np.testing.assert_allclose(law.sum(1), p[:, ::-1], atol=1e-13)
    np.testing.assert_allclose(law, couple(b, a, s).transpose(0, 2, 1), atol=1e-13)


def test_endpoint_likelihood_and_fast_balance():
    rng = np.random.default_rng(515)
    a, b = [order_laws(rng.dirichlet(np.ones(13), 40)) for _ in range(2)]
    s = rng.uniform(-1, 1, 40)
    x, y = rng.integers(13, size=(2, 40))
    i = np.arange(len(x))
    ratio = likelihood_ratios(a, b, x, y)
    base = couple(a, b, 0)
    for j, endpoint in enumerate([-1, 1]):
        law = couple(a, b, endpoint)
        np.testing.assert_allclose(ratio[:, j], law[i, x, y] / base[i, x, y])
    full = couple(a, b, s)
    expected = (np.tril(full, -1) - np.triu(full, 1)).sum((1, 2))
    np.testing.assert_allclose(superiority(a, b, s), expected, atol=1e-14)
    np.testing.assert_allclose(superiority(b, a, s), -expected, atol=1e-14)
    np.testing.assert_allclose(
        full[i, x, y], base[i, x, y] * (1 - abs(s) + abs(s) * ratio[i, (s > 0).astype(int)])
    )


def test_maximum_and_cold_start():
    assert fit_strength(np.empty((0, 2))) == fit_strength(np.ones((8, 2))) == 0
    r = np.array([[0.0, 3.0], [0.8, 2.0], [0.4, 0.2]])
    a = fit_strength(r)
    assert 0 < a < 1 and fit_strength(r[:, ::-1]) == pytest.approx(-a)

    def gain(w):
        return np.log(1 - abs(w) + abs(w) * r[:, int(w > 0)]).sum() - 10 * w * w

    assert gain(a) >= max(gain(w) for w in np.linspace(-0.999, 0.999, 301))


def test_invalid_and_unequal_support():
    a = order_laws([[0.0, 1.0]])
    b = order_laws([[0.1, 0.2, 0.7]])
    assert couple(a, b, 1).shape == (1, 2, 3)
    for bad in (np.nan, True, 2, [-1, 1]):
        with pytest.raises(ValueError):
            couple(a, b, bad)
    with pytest.raises(ValueError):
        superiority(a, b, 1)
    with pytest.raises(ValueError):
        likelihood_ratios(a, b, [0], [2])
    with pytest.raises(ValueError):
        couple(a, order_laws([[1, 0]], 5), 0.1)
    with pytest.raises(ValueError):
        fit_strength([[np.inf, 0]])
    with pytest.raises(ValueError):
        order_laws([[0.4, 0.6]], 1)
