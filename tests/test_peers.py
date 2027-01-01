import numpy as np
import pytest

from statseye_lab.peers import peer_totals


def test_interleaved_sides_and_singleton():
    actual = peer_totals(["home", "away", "home", "solo", "away", "home"], [10, 20, 30, 40, 50, 60])
    np.testing.assert_array_equal(actual, [90, 50, 70, 0, 20, 40])


def test_own_value_never_enters_own_sum_even_temporarily():
    v = np.array([1.0, 1e28, 2.0])
    group = [1, 1, 1]
    assert peer_totals(group, v)[1] == 3.0
    v[1] = -v[1]
    assert peer_totals(group, v)[1] == 3.0


def test_multicolumn_follows_explicit_exclusions():
    rng = np.random.default_rng(270)
    for n in (1, 3, 27, 300):
        group = rng.integers(-2, 10, size=n)
        x = rng.normal(size=(n, 6))
        expected = np.array(
            [x[(group == k) & (np.arange(n) != i)].sum(axis=0) for i, k in enumerate(group)]
        )
        np.testing.assert_allclose(peer_totals(group, x), expected, atol=1e-12)


@pytest.mark.parametrize(
    ("keys", "values"),
    [
        ([], []),
        ([True], [1]),
        ([0, 1], [1]),
        ([1.25], [2]),
        ([0], [np.inf]),
        (["a"], [np.nan]),
        ([[1]], [[1]]),
        ([1], [[]]),
        ([1], [[[2]]]),
        ([1] * 3, [1e308] * 3),
    ],
)
def test_reject_invalid_grouping_and_overflow(keys, values):
    with pytest.raises(ValueError):
        peer_totals(keys, values)
