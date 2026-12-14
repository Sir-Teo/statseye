import numpy as np
import pytest

from statseye.remainder import Remainder, partial_count


def test_thinning_row_fractions_and_fold_overflow():
    base = np.array([[0, 0, 1], [0, 0, 1], [1, 0, 0]], float)
    seen = [0, 1, 2]
    half = partial_count(base, seen, 0.5)
    np.testing.assert_allclose(half, [[0.25, 0.5, 0.25], [0, 0.25, 0.75], [0, 0, 1]])
    np.testing.assert_allclose(partial_count(base, seen, [0.5, 0.5, 0.5]), half)
    np.testing.assert_allclose(partial_count(base, seen, [0.2, 0.3, 0.4])[0], [0.04, 0.32, 0.64])


def test_conditional_binomial_mass_and_impossible_state():
    p = np.full((2, 3), 1 / 3)
    np.testing.assert_allclose(
        partial_count(p, [1, 0], [0.25, 0.5], condition=True),
        [[0, 0.4, 0.6], [4 / 7, 2 / 7, 1 / 7]],
    )
    with pytest.raises(ValueError, match="impossible"):
        partial_count([[1, 0, 0]], [2], 0.5, condition=True)


@pytest.mark.parametrize("bad", [0, 1, float("nan"), [0.2, 0.3], [-1]])
def test_reject_bad_exposure(bad):
    with pytest.raises(ValueError):
        partial_count([[0.4, 0.6]], [0], bad)


def test_leaf_probabilities_equal_weight_and_signed_revisions():
    law = Remainder(4)
    keys = [[0, 10], [0, 99], [1, 10], [0, 55]]
    seen = [2, 2, 1, 3]
    actual = [1, 2, 3, 1]
    law.update(keys[:2], seen[:2], actual[:2])
    law.update(keys[2:], seen[2:], actual[2:])
    x = [[0, 10], [1, 3], [15, 77]]
    with pytest.raises(ValueError, match="no released"):
        law.predict(x, [1, 2, 0])
    out = law.predict(x, [1, 2, 0], fallback=[[0.25] * 4] * 3)
    np.testing.assert_allclose(out, [[7 / 12, 1 / 6, 0, 1 / 4], [0, 0, 0, 1], [0.25] * 4])
    other = Remainder(4)
    other.update(keys, seen, actual)
    np.testing.assert_array_equal(out, other.predict(x, [1, 2, 0], fallback=[[0.25] * 4] * 3))
    with pytest.raises(ValueError):
        law.update([[1, 2]], [0], [4])
    with pytest.raises(ValueError):
        law.update([[1]], [2], [2])
    np.testing.assert_array_equal(out, law.predict(x, [1, 2, 0], fallback=[[0.25] * 4] * 3))


def test_invalid_mass_and_cold_start():
    law = Remainder(3)
    np.testing.assert_array_equal(law.predict([[5]], [0], fallback=[[1, 0, 0]]), [[1, 0, 0]])
    for prior in ([[0.7, 0.6]], [[1.1, -0.1]], [[np.nan, 0.1]]):
        with pytest.raises(ValueError):
            partial_count(prior, [0], 0.5)
    for x in ([0.5], [-1], [2], [True]):
        with pytest.raises(ValueError):
            partial_count([[0.5, 0.5]], x, 0.5)


def test_replay_groups_equal_times_and_preserves_input_order():
    from statseye.remainder import replay_remainder

    args = dict(
        assignments=[[0], [0], [0], [0], [0]],
        observed=[1, 0, 1, 1, 0],
        size=4,
        decision=[12, 1, 8, 8, 5],
        released=[17, 8, 12, 14, 6],
        evaluate=[True, False, True, True, True],
        fallback=np.eye(4),
    )
    p = replay_remainder(final=[0, 2, 1, 3, 1], **args)
    np.testing.assert_allclose(
        p, [[0, 1 / 3, 1 / 3, 1 / 3], [0, 0, 0.5, 0.5], [0, 0, 0.5, 0.5], [0, 0, 0, 1]]
    )
    altered = replay_remainder(final=[1, 2, 2, 0, 1], **args)
    np.testing.assert_array_equal(altered[1:], p[1:])
    assert not np.array_equal(altered[0], p[0])
    for change in [
        dict(released=[12, 8, 12, 14, 6]),
        dict(evaluate=[1] * 5),
        dict(decision=[0.1] * 5),
        dict(fallback=np.eye(3)),
    ]:
        with pytest.raises(ValueError):
            replay_remainder(final=[0, 2, 1, 3, 1], **(args | change))


def test_replay_matches_independent_brute_force_with_pending_results():
    from statseye.remainder import replay_remainder

    rng = np.random.default_rng(351)
    n, size = 193, 11
    cells = rng.integers(-4, 9, (n, 5))
    observed = rng.integers(size, size=n)
    final = rng.integers(size, size=n)
    times = rng.integers(-10, 60, size=n)
    ready = times + rng.integers(1, 20, size=n)
    evaluate = rng.random(n) < 0.8
    fallback = rng.dirichlet(np.ones(size), size=evaluate.sum())
    p = replay_remainder(
        cells,
        observed,
        final,
        size=size,
        decision=times,
        released=ready,
        evaluate=evaluate,
        fallback=fallback,
    )
    expected = fallback.copy()
    for j, i in enumerate(np.flatnonzero(evaluate)):
        laws = []
        for column in cells.T:
            mask = (ready <= times[i]) & (column == column[i])
            if mask.any():
                totals = (observed[i] + final[mask] - observed[mask]).clip(0, size - 1)
                laws.append(np.bincount(totals, minlength=size) / len(totals))
        if laws:
            expected[j] = np.mean(laws, axis=0)
    np.testing.assert_allclose(p, expected, atol=1e-14, rtol=0)
