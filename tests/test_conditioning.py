from statistics import NormalDist

import pytest
from hypothesis import given
from hypothesis import strategies as st

np = pytest.importorskip("numpy")
from statseye.conditioning import RelatedForecast, adjust_mass, location_scale, rank_sum, stabilize  # noqa: E402


def test_two_outcomes_and_immutable_inputs():
    prior = np.array([0.4, 0.5])
    k = np.array([[1.0, 0.5], [0.5, 1.0]])
    model = RelatedForecast(prior, k)
    prior[:] = 0
    k[:] = 0
    model.covariance[:] = 0
    np.testing.assert_allclose(model.estimate([0.8, 0.1], 1), [0.3, 0.6])
    np.testing.assert_allclose(model.estimate([np.nan, 0.1], 1), [0.3, 0.5])
    np.testing.assert_allclose(model.estimate([np.nan, np.nan], 1), [0.4, 0.5])


def test_psd_repair_and_exclusions():
    k, removed = stabilize([[1, 2], [2, 1]])
    assert removed == pytest.approx(1)
    np.testing.assert_allclose(k, np.full((2, 2), 1.5))
    model = RelatedForecast([0.5] * 3, np.ones((3, 3)))
    same = np.equal.outer([0, 0, 1], [0, 0, 1])
    p = model.estimate([0.3, 0.4, 0.9], 1, exclude=same)
    q = model.estimate([np.nan, 0.99, 0.9], [9, 0.01, 1], exclude=same)
    np.testing.assert_allclose(p[:2], [0.7, 0.7])
    np.testing.assert_array_equal(p[:2], q[:2])
    assert p[2] != q[2]


def test_masks_and_noise_rejected():
    m = RelatedForecast([0.4], [[1.0]])
    for bad in [np.nan, 0, -1, np.inf]:
        with pytest.raises(ValueError):
            m.estimate([0.5], bad)
    for mask in [[[1]], [True]]:
        with pytest.raises(ValueError):
            m.estimate([0.5], 1, exclude=mask)
    with pytest.raises(ValueError):
        m.estimate([1.1], 1)


@pytest.mark.parametrize("bad", [[], [1], [[1, 2]], [[1, 2], [3, 4]], [[np.nan]], [[-1]]])
def test_invalid_matrix(bad):
    with pytest.raises(ValueError):
        stabilize(bad)


def test_single_threshold_closed_form_and_missing_group():
    corr = np.array([[1.0, -0.5], [-0.5, 1.0]])
    change = location_scale([0.5], [0], [0.8], 0.01, corr)
    g = NormalDist().pdf(0)
    shift = 0.3 * g / (g * g + 0.01)
    np.testing.assert_allclose(change, [[shift, 0], [-shift * 0.5, 0]])
    np.testing.assert_allclose(
        location_scale([0.5], [0], [0.8], 0.01, corr, mode="cross"), [[0, 0], [-shift * 0.5, 0]]
    )
    np.testing.assert_array_equal(location_scale([], [], [], 0.01, corr), np.zeros((2, 2)))
    np.testing.assert_array_equal(
        location_scale([0.1], [0], [np.nan], 0.01, corr), np.zeros((2, 2))
    )


def test_held_out_stat_includes_precision_and_missingness():
    p = [0.5, 0.4, 0.2]
    ids = [0, 0, 1]
    corr = [[1, 0.8], [0.8, 1]]
    a = location_scale(p, ids, [0.6, 0.5, 0.3], 0.1, corr, mode="cross")
    b = location_scale(p, ids, [0.1, np.nan, 0.3], [4, 2, 0.1], corr, mode="cross")
    np.testing.assert_array_equal(a[0], b[0])
    assert a[1, 0] != b[1, 0]
    same = location_scale(p, ids, [0.6, 0.5, np.nan], 0.1, corr, mode="same")
    np.testing.assert_array_equal(same[1], [0.0, 0.0])


@pytest.mark.parametrize(
    "ids,corr",
    [([1], [[1]]), ([0.5], [[1]]), ([-1], [[1]]), ([0], [[0.8]]), ([0], [[1, 2], [2, 1]])],
)
def test_invalid_stat_or_correlation(ids, corr):
    with pytest.raises(ValueError):
        location_scale([0.5], ids, [0.5], 1, corr)


def test_exact_probit_update():
    p = adjust_mass([0.5, 0, 0.5], 1.0, 0.0, retain=0)
    assert p[2] == pytest.approx(NormalDist().cdf(1.0))
    assert p[1] == 0
    for args in [([0.5], 0, 0), ([1], 0, -1), ([1], np.inf, 0), ([1.1, -0.1], 0, 0)]:
        with pytest.raises(ValueError):
            adjust_mass(*args)


@given(st.lists(st.integers(0, 500), min_size=1, max_size=24), st.floats(-4, 4), st.floats(-0.9, 1))
def test_valid_discrete_distribution(counts, loc, scale):
    counts[0] += 1
    p = np.array(counts) / sum(counts)
    q = adjust_mass(p, loc, scale)
    assert q.sum() == pytest.approx(1.0)
    assert (q >= 0.05 * p).all()
    assert (q[p == 0] == 0).all()
    np.testing.assert_array_equal(adjust_mass(p, 0, 0), p)


def test_correlated_rank_sum():
    p = [0.5, 0.5]
    positive = 2 * np.eye(2)
    negative = positive[::-1]
    np.testing.assert_allclose(rank_sum(p, [(p, positive)]), [0.5, 0, 0.5])
    np.testing.assert_allclose(rank_sum(p, [(p, negative)]), [0, 1, 0])
    np.testing.assert_allclose(rank_sum(p, [(p, positive), (p, negative)]), [0, 0.5, 0.5, 0])
    a, b = [0.2, 0.0, 0.8], [0.33, 0.67]
    np.testing.assert_allclose(rank_sum(a, [(b, np.ones((6, 6)))]), np.convolve(a, b))
    for bad in [[], [(b, [[1]])], [(b, [[1, 0], [1, 0]])], [(b, [[3, -1], [-1, 3]])]]:
        with pytest.raises(ValueError):
            rank_sum(a, bad)
