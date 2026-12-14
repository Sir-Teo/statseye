import numpy as np
import pytest

from statseye.conversion import conversion_joint


def test_binomial_mixture_and_support():
    p = np.array([[0.2, 0.3, 0.5], [0.4, 0.5, 0.1]])
    j = conversion_joint(p, [0.5, 0.25])
    np.testing.assert_allclose(j.sum(2), p)
    np.testing.assert_allclose(j[0, 2], [0.125, 0.25, 0.125])
    np.testing.assert_allclose(j.sum(1) @ np.arange(3), [0.65, 0.175])
    assert not np.triu(j, k=1).any()


def test_beta_binomial_and_deterministic_limits():
    # Beta(1,1) gives uniform success counts at each fixed opportunity count.
    p = np.eye(5)
    joint = conversion_joint(p, 0.5, concentration=2)
    for i, v in enumerate(joint):
        np.testing.assert_allclose(v[i, : i + 1], 1 / (i + 1))
    for c in (None, 1e-20, 1e20):
        np.testing.assert_array_equal(
            conversion_joint(p, 0, concentration=c).sum(1)[:, 0], np.ones(5)
        )
        np.testing.assert_array_equal(conversion_joint(p, 1, concentration=c).sum(1), p)


@pytest.mark.parametrize(
    "rate,c",
    [
        (-0.01, None),
        (1.1, None),
        (np.nan, 2),
        ([0.3, 0.5], None),
        (0.5, 0),
        (0.5, np.inf),
        (0.5, [2]),
    ],
)
def test_invalid_rates_and_concentration(rate, c):
    with pytest.raises(ValueError):
        conversion_joint([[0.2, 0.8]], rate, concentration=c)


def test_history_sorted_by_release_with_inclusive_cutoff_and_unseen_entity():
    from statseye.conversion import ConversionHistory

    h = ConversionHistory(["a", "b", "a", "a"], [5, 4, 1, 10], [3, 2, 1, 0], [20, 10, 12, 30])
    queries = [9, 12, 20, 30]
    np.testing.assert_allclose(h.pooled(queries), [0.5, 0.6, 0.6, 0.3])
    stats = h.summary(["a", "b", "z", "a"], queries, window=2, strength=5)
    np.testing.assert_allclose(stats[:, 0], [0, 1, 0, 2])
    np.testing.assert_allclose(stats[3], [2, 7.5, 1.5, 2.5, 1.5, 4.5 / 20])
    assert stats[2, -1] == pytest.approx(0.6)
    table = h.predict([[0.0, 1.0]], ["z"], [20])
    assert table[0, 1, 1] == pytest.approx(0.6)
    with pytest.raises(ValueError):
        h.summary(["a"], [12], window=0)
    with pytest.raises(ValueError):
        ConversionHistory(["p"], [1], [2], [0])
    with pytest.raises(ValueError):
        h.summary(["a"], [10.5])
