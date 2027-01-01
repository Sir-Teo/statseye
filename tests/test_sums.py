from itertools import product
from math import prod

import pytest
from hypothesis import given
from hypothesis import strategies as st

np = pytest.importorskip("numpy")
from statseye.sums import SumBridge, include_absence, split_absence  # noqa: E402
from statseye_lab.team import TeamAllocation, playing_time  # noqa: E402


@given(
    st.lists(st.lists(st.integers(1, 100), min_size=1, max_size=4), min_size=1, max_size=4),
    st.integers(0, 12),
)
def test_brute_force_marginals(weights, limit):
    parts = [np.asarray(p) / sum(p) for p in weights]
    model = SumBridge(parts, limit=limit)
    prior = np.zeros(model.limit + 1)
    result = [np.zeros_like(p) for p in parts]
    states = list(product(*(range(len(p)) for p in parts)))
    cells = [
        (s, prod(p[j] for p, j in zip(parts, s, strict=True)))
        for s in states
        if sum(s) <= model.limit
    ]
    for state, prob in cells:
        prior[sum(state)] += prob
    np.testing.assert_allclose(prior / model.retained, model.prior)
    desired = np.arange(1, len(prior) + 1) ** 2
    desired = desired / desired.sum()
    for state, prob in cells:
        for i, x in enumerate(state):
            result[i][x] += prob * desired[sum(state)] / prior[sum(state)]
    for observed, expected in zip(model.marginals(desired), result, strict=True):
        np.testing.assert_allclose(observed, expected, atol=1e-12)
    draws = model.sample(np.arange(len(prior)), rng=np.random.default_rng(0))
    np.testing.assert_array_equal(draws.sum(1), np.arange(len(prior)))


def test_sum_sample_moments_and_input_isolation():
    parts = np.array([[0.8, 0.2], [0.4, 0.6]])
    model = SumBridge(parts)
    parts[:] = 0
    target = [0.2, 0.6, 0.2]
    p, q = model.marginals(target)
    assert p[1] == pytest.approx(0.2 + 0.6 / 7)
    assert p[1] + q[1] == pytest.approx(1.0)
    rng = np.random.default_rng(3)
    totals = rng.choice(3, size=20000, p=target)
    draws = model.sample(totals, rng=rng)
    np.testing.assert_array_equal(draws.sum(1), totals)
    np.testing.assert_allclose(draws.mean(0), [p[1], q[1]], atol=0.01)


def test_sparse_zero_support_and_short_target():
    model = SumBridge([[0, 1], [0.5, 0, 0.5]])
    a, b = model.marginals([0, 1])
    np.testing.assert_array_equal(a, [0, 1])
    np.testing.assert_array_equal(b, [1, 0, 0])
    assert model.sample([], rng=np.random.default_rng()).shape == (0, 2)
    for invalid in [[0.1, 0.9], [0, 0, 0, 0, 1], [0.1, 0.1], [np.nan]]:
        with pytest.raises(ValueError):
            model.marginals(invalid)
    for invalid in [[0], [2], [4], [-1], [1.0]]:
        with pytest.raises(ValueError):
            model.sample(invalid, rng=np.random.default_rng())


@pytest.mark.parametrize(
    "parts,limit",
    [([], None), ([[0.4]], None), ([[0, 1]], 0), ([[1]], -1), ([[1]], True), ([[-1.0, 2.0]], None)],
)
def test_reject_invalid_inputs(parts, limit):
    with pytest.raises(ValueError):
        SumBridge(parts, limit=limit)


def test_absence_and_active_zero_are_distinct():
    conditional = [0.5, 0.5]
    np.testing.assert_array_equal(include_absence(0.5, conditional), [0.75, 0.25])
    q, law = split_absence([1, 0], 0.5, conditional)
    assert q == pytest.approx(1 / 3)
    np.testing.assert_array_equal(law, [1, 0])
    q, law = split_absence([1, 0], 0, conditional)
    assert q == 0
    np.testing.assert_array_equal(law, conditional)
    with pytest.raises(ValueError):
        split_absence([0.5, 0.5], 0, conditional)


def test_team_reserve_and_inactive_players():
    rng = np.random.default_rng(431)
    team = TeamAllocation([0.0, 1.0, 0.5], [[0, 1], [0.5, 0.5], [0.5, 0.5]], [0.9, 0.1])
    total = [0.3, 0.4, 0.2, 0.1]
    q, p, rest = team.revise(total)
    assert q[0] == 0 and q[1] == 1
    assert q @ np.stack(p)[:, 1] + rest[1] == pytest.approx(1.1)
    totals = rng.choice(4, size=15000, p=total)
    out = team.sample(totals, rng=rng)
    np.testing.assert_array_equal(out.counts.sum(1) + out.unlisted, totals)
    np.testing.assert_allclose(out.active.mean(0), q, atol=0.015)
    assert not out.counts[~out.active].any()
    assert (out.active[:, 1] & (out.counts[:, 1] == 0)).any()


def test_workload_preserves_slots_even_on_short_roster():
    active = np.array([[1, 1, 1, 1], [0, 0, 0, 0], [1, 0, 0, 0], [1, 1, 1, 1]], bool)
    durations = np.array([40, 40, 45, 45])
    minutes, extra = playing_time(
        active, [1000, 1, 1, 1], durations, 3, unlisted=np.array([False, False, True, True])
    )
    np.testing.assert_allclose(minutes.sum(1) + extra, 3 * durations)
    assert (minutes[~active] == 0).all() and (minutes[active] > 0).all()
    assert (minutes <= durations[:, None] + 1e-10).all()
    assert extra[0] == 0 and extra[1] == 120 and extra[2] == 90 and extra[3] > 0
    assert minutes[0, 0] == pytest.approx(40)
    with pytest.raises(ValueError):
        playing_time(active, [0, 1, 1, 1], durations, 3)
    with pytest.raises(ValueError):
        playing_time(active, 1, durations, 1, minimum=20)


def test_ordered_allocation_probability():
    model = SumBridge([[0.25, 0.75], [0.6, 0.4]], limit=1)
    q = [0.7, 0.3]
    assert model.probability([0, 0], q) == pytest.approx(0.7)
    assert model.probability([0, 1], q) == pytest.approx(0.3 * 0.1 / 0.55)
    assert model.probability([1, 0], q) == pytest.approx(0.3 * 0.45 / 0.55)
    assert model.probability([1, 1], q) == 0
    for bad in [[-1, 1], [0], [0.5, 0.5]]:
        with pytest.raises(ValueError):
            model.probability(bad, q)


@pytest.mark.parametrize("limit", [None, 0, 1, 5, 10])
def test_leave_one_out_matches_rebuilding_each_model(limit):
    rng = np.random.default_rng(220)
    for lens in ([3], [1, 3, 4, 2], [5, 7, 3, 1, 3, 1]):
        observed = [rng.dirichlet(np.ones(n)) for n in lens]
        hidden = [rng.dirichlet(np.ones(n)) for n in lens]
        model = SumBridge(observed, limit=limit)
        target = rng.dirichlet(np.ones(len(model.prior)))
        actual = model.leave_one_out(target, hidden)
        for j, p in enumerate(actual):
            parts = observed.copy()
            parts[j] = hidden[j]
            ref = SumBridge(parts, limit=limit).marginals(target)[j]
            np.testing.assert_allclose(p, ref, atol=1e-14)
            parts[j] = np.eye(lens[j])[0]
            changed = SumBridge(parts, limit=limit).leave_one_out([1], hidden)
            np.testing.assert_array_equal(changed[j], model.leave_one_out([1], hidden)[j])


def test_exclusion_drops_own_distribution_including_structural_zeros():
    a = SumBridge([[0.1, 0.9], [0.7, 0.3], [0.3, 0.7]])
    b = SumBridge([[0, 1], [0.7, 0.3], [0.3, 0.7]])
    hidden = [[0.6, 0.4]] * 3
    target = [0, 0.5, 0.5]
    x = a.leave_one_out(target, hidden)
    y = b.leave_one_out(target, hidden)
    np.testing.assert_array_equal(x[0], y[0])
    assert not np.allclose(x[1], y[1])
    for bad in ([], hidden[:2], [[1]] * 3, [[0, 0]] * 3):
        with pytest.raises(ValueError):
            a.leave_one_out(target, bad)
    with pytest.raises(ValueError):
        b.leave_one_out([1], hidden)
