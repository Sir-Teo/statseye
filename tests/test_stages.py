from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from statseye.backoff import Backoff
from statseye.conversion import conversion_joint
from statseye_lab.efficiency import WorkloadAdjustment, workload_joint
from statseye_lab.stages import StageForecast, categorical_replay, stage_replay


def test_delayed_categories_match_streaming_reference():
    rng = np.random.default_rng(431)
    x = rng.integers(-2, 3, (200, 3))
    y = rng.integers(-1, 4, len(x))
    t = rng.integers(0, 30, len(x))
    ready = t + rng.integers(1, 6, len(x))
    pred = categorical_replay(x, t, ready, y, classes=4, strength=5)

    def stamp(n):
        return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=int(n))

    model = Backoff(list("0123"), strength=5)
    for n in np.unique(np.r_[t, ready]):
        for i in np.flatnonzero((ready == n) & (y >= 0)):
            model.observe(
                list(map(str, x[i])), str(y[i]), issued_at=stamp(t[i]), available_at=stamp(n)
            )
        for i in np.flatnonzero(t == n):
            expected = model.forecast(list(map(str, x[i])), at=stamp(n))
            np.testing.assert_allclose(pred[i], expected, rtol=0, atol=1e-14)


def test_identical_issue_times_skip_unreached_and_pending_labels():
    x = np.empty((5, 0), int)
    a = stage_replay([x, x], [0, 0, 3, 4, 4], [3, 4, 6, np.inf, 7], [0, 2, 1, -1, 0])
    np.testing.assert_allclose(
        a.conditional, [[0.5, 0.5], [0.5, 0.5], [1 / 3, 0.5], [0.5, 2 / 3], [0.5, 2 / 3]]
    )
    b = stage_replay([x, x], [0, 0, 3, 4, 4], [3, 4, 6, np.inf, 7], [0, 2, 0, 2, 2])
    np.testing.assert_array_equal(a.probabilities, b.probabilities)


def test_conditional_loss_and_no_double_counting():
    a = StageForecast([[0.7, 0.4, 0.2]] * 4)
    y = np.arange(4)
    np.testing.assert_allclose(a.probabilities[0], [0.3, 0.42, 0.224, 0.056])
    np.testing.assert_allclose(a.losses(y).sum(1), -np.log(a.probabilities[0]))
    assert a.losses(y)[0, 1:].sum() == 0
    with pytest.raises(ValueError):
        a.losses([-1, 2, 2, 3])


@pytest.mark.parametrize(
    "x,t,r,y",
    [
        ([[0.1]], [0], [1], [1]),
        ([[1]], [1], [1], [0]),
        ([[1]], [1], [2], [-1]),
        ([[1]], [1], [2], [2]),
        ([[1]], [2**54], [np.inf], [-1]),
        ([[1]], [1], [np.nan], [0]),
    ],
)
def test_reject_invalid_stages(x, t, r, y):
    with pytest.raises(ValueError):
        stage_replay([x], t, r, y)


def test_curve_preserves_distribution_and_matches_constant_rate():
    rng = np.random.default_rng(438)
    p = rng.dirichlet(np.ones(32), size=15)
    r = np.linspace(0, 1, len(p))
    q = workload_joint(p, np.broadcast_to(r[:, None], p.shape))
    np.testing.assert_allclose(q, conversion_joint(p, r), atol=1e-13, rtol=0)
    v = rng.random(p.shape)
    q = workload_joint(p, v)
    np.testing.assert_allclose(q.sum(2), p, atol=1e-13, rtol=0)
    np.testing.assert_allclose(q @ np.arange(32), p * np.arange(32) * v, atol=1e-12, rtol=0)
    assert np.triu(q, 1).sum() == 0


def test_every_count_uses_its_own_rate():
    q = workload_joint([[0.2, 0.5, 0.3]], [[0.6, 1, 0]])
    np.testing.assert_allclose(q[0], [[0.2, 0, 0], [0, 0.5, 0], [0.3, 0, 0]])
    for v in ([[0.5]], [[0.2, np.nan, 0.4]], [[1, 0, 1.1]]):
        with pytest.raises(ValueError):
            workload_joint([[0.2, 0.5, 0.3]], v)


def test_workload_cold_start_and_forecast_only_inference():
    a = np.tile([0.1, 0.5, 0.4], (4, 1))
    b = np.tile([0.6, 0.3, 0.1], (4, 1))
    rates = np.array([0.4, 0.5, 0.6, 0.7])
    empty = np.zeros(4, int)
    cold = WorkloadAdjustment.fit(a, b, rates, empty, empty)
    np.testing.assert_array_equal(cold.rates(a, b, rates), np.broadcast_to(rates[:, None], a.shape))
    model = WorkloadAdjustment.fit(a, b, rates, [1, 2, 2, 1], [1, 0, 0, 1])
    single = model.rates(a[:1], b[:1], rates[:1])
    assert single[0, 1] > single[0, 2]
    np.testing.assert_allclose(single, model.rates(a, b, rates)[:1])
    assert np.isfinite(model.rates([[1, 0]], [[1, 0]], [0.5])).all()


@pytest.mark.parametrize("attempts,made", [([1], [2]), ([3], [0]), ([0], [-1]), ([1.5], [1])])
def test_invalid_training_counts(attempts, made):
    with pytest.raises(ValueError):
        WorkloadAdjustment.fit([[0, 1, 0]], [[0, 1, 0]], [0.5], attempts, made)
