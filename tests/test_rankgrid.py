import numpy as np
import pytest

from statseye_lab.rankgrid import conditional_counts, observed_ranks, rank_mass


@pytest.mark.parametrize("bins", [(3, 3), (6, 1), (1, 6), (2, 4)])
def test_rank_decomposition_and_conditioning(bins):
    a = np.array([[0.4, 0.1, 0], [0, 0, 0], [0.06, 0.22, 0.22]])
    b = np.array([[0.1, 0], [0.2, 0.7]])
    u = rank_mass(a, bins=bins)
    v = rank_mass(b, bins=bins)
    n = np.prod(bins)
    np.testing.assert_allclose(u.sum((0, 1)), 1 / n)
    np.testing.assert_allclose(v.sum((0, 1)), 1 / n)
    np.testing.assert_allclose(u.sum(2), a)
    density = np.eye(n) * n * 0.7 + 0.3
    joint = np.einsum("abi,ij,cdj->abcd", u, density, v)
    np.testing.assert_allclose(joint.sum((0, 1)), b)
    np.testing.assert_allclose(joint.sum((2, 3)), a)
    x, y = np.where(a > 0)
    evidence = observed_ranks(np.repeat(a[None], len(x), axis=0), x, y, bins=bins)
    for i, j, w in zip(x, y, evidence, strict=True):
        np.testing.assert_allclose(
            conditional_counts(b, density, w, bins=bins), joint[i, j] / a[i, j]
        )
    np.testing.assert_allclose(conditional_counts(b, density, u.sum((0, 1)), bins=bins), b)


def test_invalid_rank_grid_and_scenario():
    table = np.eye(2) / 2
    for bins in [(1, 0), (True, 2), None, (1,)]:
        with pytest.raises(ValueError):
            rank_mass(table, bins=bins)
    for a, b in [(0, 1), (0.0, 0), (-1, 0)]:
        with pytest.raises(ValueError):
            observed_ranks([table], [a], [b])
    with pytest.raises(ValueError):
        rank_mass([[2, 0]])
    with pytest.raises(ValueError):
        conditional_counts(table, np.ones((2, 9)), [0, 0])
    with pytest.raises(ValueError):
        conditional_counts(table, np.eye(9), np.ones(9) / 9)
