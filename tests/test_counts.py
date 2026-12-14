from itertools import product

import pytest
from hypothesis import given
from hypothesis import strategies as st

np = pytest.importorskip("numpy")
from statseye.counts import CountTriple, balanced_subset, fit_rank_cube, subset_joint  # noqa: E402


def test_fit_nontrivial_pair_densities_and_total():
    raw = np.array([[[0.23, 0.13], [0.10, 0.04]], [[0.04, 0.10], [0.13, 0.23]]])
    ab, ac, bc = [raw.sum(axis) * 4 for axis in (2, 1, 0)]
    cube = fit_rank_cube(ab, ac, bc)
    for axis, p in enumerate((bc, ac, ab)):
        np.testing.assert_allclose(cube.sum(axis), p / 4, atol=1e-11)
    margins = ([0.3, 0.7], [0.1, 0, 0.9], [0.2, 0.4, 0.1, 0.3])
    m = CountTriple(*margins, cube)
    cube[:] = 0
    matrix = np.zeros(m.shape)
    sums = np.zeros(7)
    for y in product(*map(range, m.shape)):
        matrix[y] = m.probability(*y)
        sums[sum(y)] += matrix[y]
    np.testing.assert_allclose(sums, m.sum_mass(), atol=1e-12)
    for axis, p in enumerate(margins):
        np.testing.assert_allclose(matrix.sum(tuple(i for i in range(3) if i != axis)), p)
    assert m.probability(-1, 1, 1) == m.probability(0, 3, 0) == 0
    with pytest.raises(ValueError):
        m.probability(0.0, 0, 0)


def test_perfect_rank_alignment_and_sampling():
    p = [0.5, 0.5]
    pair = np.eye(2) * 2
    m = CountTriple(p, p, p, fit_rank_cube(pair, pair, pair))
    np.testing.assert_array_equal(m.sum_mass(), [0.5, 0.0, 0.0, 0.5])
    draws = m.sample(500, rng=np.random.default_rng(1))
    assert (draws[:, 0] == draws[:, 2]).all() and (draws[:, 0] == draws[:, 1]).all()
    assert 0.4 < draws.mean() < 0.6
    assert m.sample(0, rng=np.random.default_rng(1)).shape == (0, 3)
    with pytest.raises(ValueError):
        fit_rank_cube(pair, pair, pair[::-1])


def test_independent_grid_and_impossible_support():
    p = [0.2, 0.8]
    m = CountTriple(p, p, p, np.ones((1, 1, 1)))
    np.testing.assert_allclose(m.sum_mass(), np.convolve(p, np.convolve(p, p)))
    with pytest.raises(ValueError):
        CountTriple(p, p, p, np.ones((2, 2, 2)))
    with pytest.raises(ValueError):
        fit_rank_cube([[1]], [[1]], [[1]])
    with pytest.raises(ValueError):
        subset_joint([1.0], [0.0, 1.0], np.ones((2, 2)))


@pytest.mark.parametrize("units", [1, 2, 3, 10])
def test_legal_row_distribution(units):
    a = np.array([0.1, 0.2, 0.3, 0.4])
    b = np.array([0.25, 0.75])
    v = subset_joint(a, b, np.ones((2, 2)), units=units)
    np.testing.assert_allclose(v.sum(1), a)
    assert (v[:units, 1] == 0).all()
    np.testing.assert_allclose(v[units:, 1], a[units:] * 0.75)


def test_binding_constraints_and_nonuniform_odds():
    p = [0.1, 0.4, 0.5]
    np.testing.assert_allclose(balanced_subset(p, p, reserve=0), np.diag(p), atol=1e-12)
    w = balanced_subset(p, [0.6, 0.4], weighted=True)
    np.testing.assert_allclose(w.sum(0), [0.6, 0.4])
    assert (w[2, 1] / w[2, 0]) / (w[1, 1] / w[1, 0]) == pytest.approx(1.5)


@given(
    st.lists(st.integers(0, 500), min_size=1, max_size=20),
    st.lists(st.integers(0, 500), min_size=1, max_size=14),
    st.integers(1, 4),
)
def test_balanced_allocation_exact_feasible_tails(a, b, units):
    a[-1] += 1
    b[-1] += 1
    p = np.array(a) / sum(a)
    q = np.array(b) / sum(b)
    for weighted in (False, True):
        v = balanced_subset(p, q, units=units, weighted=weighted)
        assert (v >= 0).all()
        np.testing.assert_allclose(v.sum(1), p, atol=1e-12)
        for i in range(1, len(q)):
            assert (v[: i * units, i] == 0).all()
            assert v[:, i:].sum() == pytest.approx(
                min(q[i:].sum(), 0.999 * p[i * units :].sum()), abs=1e-11
            )
