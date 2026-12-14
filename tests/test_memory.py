import numpy as np
import pytest

from statseye.memory import DecayBank


def test_visibility_uses_release_decay_uses_event():
    bank = DecayBank(3, 2, [2, 4])
    bank.release([0], [[10, 1]], exposure=[[5, 1]], observed_at=1, at=2)
    before = bank.snapshot([0, 2], at=3)
    np.testing.assert_allclose(before.numerator[0, 0], [5, 0.5])
    np.testing.assert_allclose(before.rate([4, 7])[1], [[4, 7], [4, 7]])
    bank.release([0], [[4, 2]], exposure=[[8, 1]], observed_at=0, at=4)
    later = bank.snapshot([0], at=4)
    assert later.numerator[0, 1, 0] == pytest.approx(10 * 2 ** (-3 / 4) + 2)
    assert later.rate(prior=2, strength=5)[0, 0, 0] == pytest.approx(
        (10 * 2 ** (-3 / 2) + 1 + 10) / (5 * 2 ** (-3 / 2) + 2 + 5)
    )
    np.testing.assert_allclose(before.rate()[0, 0], [2, 1])
    before.exposure[:] = 0
    np.testing.assert_array_equal(bank.snapshot([0], at=4).exposure, later.exposure)
    with pytest.raises(ValueError):
        bank.snapshot([0], at=3)
    with pytest.raises(ValueError):
        bank.release([0], [[1, 1]], observed_at=1, at=3)


def test_missing_is_not_a_zero_and_duplicates_sum_by_exposure():
    bank = DecayBank(2, 3, [1])
    bank.release(
        [1, 1],
        [[0, np.nan, 1], [8, 8, 2]],
        exposure=[[2, 2, 1], [2, 2, np.nan]],
        observed_at=1,
        at=1,
    )
    h = bank.snapshot([1, 0, 1], at=1)
    np.testing.assert_array_equal(h.rate()[0, 0], [2, 4, 1])
    np.testing.assert_array_equal(h.exposure[0, 0], [4, 2, 1])
    np.testing.assert_array_equal(h.numerator[0], h.numerator[2])
    assert h.rate()[1].sum() == 0
    for prior, strength in ((np.nan, 1), (0, -1), (0, np.inf)):
        with pytest.raises(ValueError):
            h.rate(prior, strength)


def test_random_history_matches_brute_force_with_late_releases():
    rng = np.random.default_rng(207)
    h = np.array([2.0, 7.0, 30.0])
    bank = DecayBank(5, 3, h)
    ids = rng.integers(5, size=75)
    at = rng.integers(10, 31, size=len(ids))
    observed = at - rng.integers(10, size=len(ids))
    x = rng.normal(size=(len(ids), 3))
    x[rng.random(x.shape) < 0.1] = np.nan
    e = rng.uniform(0.3, 10, size=x.shape)
    for t in range(10, 31):
        use = at == t
        bank.release(ids[use], x[use], exposure=e[use], observed_at=observed[use], at=t)
        state = bank.snapshot(np.arange(5), at=t)
        for player in range(5):
            mask = (at <= t) & (ids == player)
            w = 2.0 ** ((observed[mask, None] - t) / h)
            actual = w.T @ np.nan_to_num(x[mask])
            volume = w.T @ np.where(np.isfinite(x[mask]), e[mask], 0)
            np.testing.assert_allclose(state.numerator[player], actual)
            np.testing.assert_allclose(state.exposure[player], volume)


@pytest.mark.parametrize(
    "ids,x,exposure,observed",
    [
        ([0], [[1]], 0, 0),
        ([0], [[1]], -1, 0),
        ([0], [[np.inf]], 1, 0),
        ([0], [[1]], 1, 4),
        ([0], [[1]], 1, np.nan),
        ([0], [1], 1, 0),
        ([2], [[1]], 1, 0),
        ([-1], [[1]], 1, 0),
        ([0.0], [[1]], 1, 0),
    ],
)
def test_invalid_release_cannot_advance_or_modify_bank(ids, x, exposure, observed):
    bank = DecayBank(2, 1, [1])
    with pytest.raises(ValueError):
        bank.release(ids, x, exposure=exposure, observed_at=observed, at=3)
    assert not bank.snapshot([0, 1], at=1).exposure.any()


@pytest.mark.parametrize(
    "args", [(1, 1, [0]), (0, 2, [1]), (1, True, [1]), (2, 1, []), (1, 1, [np.inf])]
)
def test_dimensions(args):
    with pytest.raises(ValueError):
        DecayBank(*args)
