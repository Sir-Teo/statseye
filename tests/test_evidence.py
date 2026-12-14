import pytest

np = pytest.importorskip("numpy")
from statseye.evidence import match_partitions, reconcile_events  # noqa: E402


def test_single_event_has_correct_odds_and_precision():
    p = [0.2, 0.3, 0.5]
    flag = [[True, False, False]]
    strong = reconcile_events(p, flag, [0.7], 0.01)
    weak = reconcile_events(p, flag, [0.7], 1)
    assert 0.2 < weak.mass[0] < strong.mass[0] < 0.7
    for result, v in [(strong, 0.01), (weak, 1)]:
        a = result.mass[0]
        assert np.log(4 * a / (1 - a)) + (a - 0.7) / v == pytest.approx(0, abs=1e-8)
        assert result.mass[1] / result.mass[2] == pytest.approx(0.6)
        assert result.residual <= 1e-10
        assert result.probabilities[0] == a


def test_inconsistent_observations_and_structural_zeros():
    p = np.array([[0.5, 0], [0.25, 0.25]])
    mask = np.array([[True, False], [False, False]])
    flags = np.stack([mask, mask, ~mask, p == 0])
    fit = reconcile_events(p, flags, [1.0, 0.0, 0.5, 0.9], 0.01)
    np.testing.assert_allclose(fit.mass, p)
    np.testing.assert_allclose(fit.probabilities, [0.5, 0.5, 0.5, 0])


def test_missing_reports_keep_implied_probabilities_and_skip_variance():
    p = np.array([0.25, 0.25, 0.5])
    flags = np.eye(3, dtype=bool)
    fit = reconcile_events(p, flags, [np.nan, 0.4, np.nan], [0, 0.1, np.nan])
    single = reconcile_events(p, flags[1:2], [0.4], 0.1)
    np.testing.assert_allclose(fit.mass, single.mass)
    np.testing.assert_allclose(fit.probabilities, fit.mass)
    for n in (0, 3):
        missing = reconcile_events(p, flags[:n], np.full(n, np.nan), np.nan)
        assert missing.iterations == missing.residual == 0
        np.testing.assert_array_equal(missing.mass, p)
        np.testing.assert_array_equal(missing.probabilities, p[:n])


def test_mask_partition_matches_uncompressed_optimality_and_permutations():
    rng = np.random.default_rng(203)
    prior = rng.dirichlet(np.ones(260))
    flags = np.tile(rng.random((19, 65)) < 0.4, (1, 4))
    q = rng.uniform(0.1, 0.9, len(flags))
    v = rng.uniform(0.01, 0.25, len(q))
    fit = reconcile_events(prior, flags, q, v)
    np.testing.assert_allclose(fit.probabilities, flags @ fit.mass)
    gradient = np.log(fit.mass / prior) + flags.T @ ((fit.probabilities - q) / v)
    np.testing.assert_allclose(gradient, gradient.mean(), atol=1e-7, rtol=0)
    ix = rng.permutation(len(q))
    alt = reconcile_events(prior[::-1], flags[ix, ::-1], q[ix], v[ix])
    np.testing.assert_allclose(alt.mass[::-1], fit.mass, atol=1e-12)
    assert fit.mass.sum() == pytest.approx(1)


@pytest.mark.parametrize(
    "change",
    [
        dict(prior=[0.1, 0.7]),
        dict(prior=[-0.1, 1.1]),
        dict(prior=[np.nan, 0.5]),
        dict(events=[[1, 0]]),
        dict(events=[[True]]),
        dict(probabilities=[0.1, 0.9]),
        dict(probabilities=[-0.1]),
        dict(probabilities=[np.inf]),
        dict(variance=0),
        dict(variance=np.nan),
        dict(variance=-1),
        dict(variance=[0.3, 0.1]),
        dict(tolerance=0),
        dict(tolerance=np.nan),
        dict(max_iter=True),
        dict(max_iter=0),
    ],
)
def test_reject_invalid_observations(change):
    args = dict(prior=[0.2, 0.8], events=[[True, False]], probabilities=[0.6], variance=0.1)
    with pytest.raises(ValueError):
        reconcile_events(**(args | change))


def test_iteration_limit_never_returns_unconverged_fit():
    with pytest.raises(ArithmeticError, match="converge"):
        reconcile_events([0.2, 0.8], [[True, False]], [0.99], 0.01, max_iter=1)


def test_overlapping_exact_targets_preserve_odds_ratio_and_prior():
    p = np.asfortranarray([[0.1, 0.3], [0.4, 0.2]])
    original = p.copy()
    rows, cols = np.indices(p.shape)
    first = (rows, [0.6, 0.4])
    second = (cols, [0.2, 0.8])
    m = match_partitions(p, [first, second])
    np.testing.assert_array_equal(p, original)
    np.testing.assert_allclose(m.sum(0), second[1], rtol=0, atol=1e-10)
    np.testing.assert_allclose(m.sum(1), first[1], rtol=0, atol=1e-10)
    assert m[0, 0] * m[1, 1] / (m[0, 1] * m[1, 0]) == pytest.approx(1 / 6)
    np.testing.assert_allclose(m, match_partitions(p, [second, first]), atol=1e-9)


def test_partition_handles_tiny_cells_and_zero_targets():
    p = [1e-320, 0.0, 1.0]
    m = match_partitions(p, [([0, 0, 1], [1.0, 0.0])])
    np.testing.assert_array_equal(m, [1.0, 0.0, 0.0])
    np.testing.assert_array_equal(match_partitions(p, []), p)
    with pytest.raises(ValueError, match="support"):
        match_partitions([1.0, 0.0], [([0, 1], [0.2, 0.8])])
    with pytest.raises(ArithmeticError, match="converge"):
        match_partitions([0.2, 0.8], [([0, 1], [0.1, 0.9]), ([0, 1], [0.3, 0.7])], max_iter=3)


@pytest.mark.parametrize(
    "labels,prob",
    [
        ([0, 1], [0.4, 0.4]),
        ([0, 1], [1.1, -0.1]),
        ([0, 1], [0.2, np.nan]),
        ([0.0, 1.0], [0.5, 0.5]),
        ([1, 2], [0.5, 0.5]),
        ([-1, 0], [0.5, 0.5]),
        ([0], [1.0]),
    ],
)
def test_category_validation(labels, prob):
    with pytest.raises(ValueError):
        match_partitions([0.3, 0.7], [(labels, prob)])


def test_two_way_overround_high_precision_sweep():
    for prior in np.arange(1, 100) * 0.01:
        for prices in ([0.55, 0.50], [0.62, 0.41], [0.58, 0.45]):
            fit = reconcile_events([prior, 1 - prior], np.eye(2, dtype=bool), prices, 1e-4)
            assert fit.residual <= 1e-10
            p = fit.mass[0]
            # First-order condition along the simplex.
            lhs = np.log(p * (1 - prior) / ((1 - p) * prior)) * 1e-4
            assert abs(lhs + 2 * p - 1 - prices[0] + prices[1]) < 3e-10
