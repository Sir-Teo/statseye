from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from research.reconcile.form import RelativeForm
from research.reconcile.price_path import price_path
from statseye.execution import PaperCosts
from statseye_lab.efficiency import workload_joint
from statseye_lab.reconcile import anchor_success, feasible_success, reconcile_counts


def test_conditional_odds_and_feasible_bounds():
    original = np.array([[[0.4, 0, 0], [0.12, 0.18, 0], [0.05, 0.17, 0.08]]])
    adjusted = reconcile_counts(original, [[0.55, 0.30, 0.15]], passes=0)
    np.testing.assert_allclose(adjusted.sum(2), original.sum(2), atol=1e-12)
    np.testing.assert_allclose(adjusted.sum(1), [[0.55, 0.30, 0.15]], atol=1e-12)

    def ratio(a):
        x = a[0]
        return (x[1, 1] / x[1, 0]) / (x[2, 1] / x[2, 0])

    assert ratio(original) == pytest.approx(ratio(adjusted))
    anchor = anchor_success(original, [[0.55, 0.30, 0.15]])
    np.testing.assert_allclose(anchor.sum(1), [[0.55, 0.30, 0.15]])
    assert anchor[0, 2, 1] / anchor[0, 1, 1] == pytest.approx(0.17 / 0.18)
    np.testing.assert_allclose(original.sum(1), [[0.57, 0.35, 0.08]])


def test_truncation_deterministic_borders_and_empty_attempt_rows():
    x = [[0.7, 0, 0.3], [1, 0, 0]]
    p = workload_joint(x, [[0.4] * 3] * 2)
    b = [[0, 0, 1], [0, 1, 0]]
    v = reconcile_counts(p, b, reserve=0)
    np.testing.assert_allclose(v.sum(1), x, atol=1e-12)
    np.testing.assert_allclose(v.sum(2), x, atol=1e-12)
    np.testing.assert_allclose(feasible_success(x, b, reserve=0.1), [[0.73, 0, 0.27], [1, 0, 0]])
    with pytest.raises(ValueError, match="unsupported"):
        anchor_success(p, b)


@pytest.mark.parametrize("passes", [0, 1, 8])
def test_random_batch_conserves_both_forecasts(passes):
    rng = np.random.default_rng(444)
    a, b = rng.dirichlet(np.full(24, 0.4), size=(2, 100))
    p = workload_joint(a, rng.uniform(0.03, 0.97, size=a.shape))
    q = reconcile_counts(p, b, passes=passes)
    np.testing.assert_allclose(q.sum(2), a, atol=1e-11, rtol=0)
    np.testing.assert_allclose(q.sum(1), feasible_success(a, b), atol=1e-11, rtol=0)
    assert (q >= 0).all() and not np.triu(q, 1).any()
    # Restoring a compatible success distribution should leave every cell intact.
    np.testing.assert_allclose(
        reconcile_counts(p, p.sum(1), reserve=0, passes=passes), p, atol=1e-11, rtol=0
    )


@pytest.mark.parametrize(
    "prior",
    [
        [[0.5, 0.1], [0.2, 0.2]],
        [[0.6, 0], [0.4, 0]],
        [[0.6, 0], [0.4, np.nan]],
        [[0.4, 0], [0.1, 0.1]],
    ],
)
def test_reject_illegal_counts(prior):
    with pytest.raises(ValueError):
        reconcile_counts([prior], [[0.5, 0.5]])


def test_form_tracks_releases_and_reversed_pairs():
    t = datetime(2026, 1, 1, tzinfo=UTC)
    model = RelativeForm(2, window=2, strength=1)
    x = np.array([1.0, -2])
    for sec in (1, 2, 3):
        model.observe("A", "B", x * sec, issued_at=t, available_at=t + timedelta(seconds=sec))
    when = t + timedelta(seconds=3)
    np.testing.assert_allclose(model.difference("A", "C", at=when), 5 * x / 3)
    np.testing.assert_allclose(model.difference("B", "A", at=when), -10 * x / 3)
    with pytest.raises(ValueError):
        model.difference("A", "B", at=t)
    with pytest.raises(ValueError):
        model.observe("C", "C", x, issued_at=t, available_at=when)
    with pytest.raises(ValueError):
        model.observe("A", "B", [np.nan, 1], issued_at=t, available_at=when)
    np.testing.assert_allclose(model.difference("B", "A", at=when), -10 * x / 3)


def test_friction_attribution_both_sides_and_inside():
    rng = np.random.default_rng(466)
    yes = rng.uniform(0.1, 0.9, 1000)
    ask = np.column_stack((yes, 1 + rng.uniform(0, 0.05, len(yes)) - yes))
    y, p = rng.uniform(size=(2, len(yes)))
    costs = PaperCosts(rate=0.04, ticks=1000)
    a = price_path(ask, p, costs=costs)
    b = price_path(ask[:, ::-1], 1 - p, costs=costs)
    g = a.attribution(y)
    np.testing.assert_allclose(g, b.attribution(1 - y), atol=1e-12)
    np.testing.assert_allclose(g.sum(1), (y - a.midpoint) ** 2 - (y - p) ** 2, atol=1e-12)
    np.testing.assert_allclose(g[:, 2], a.surplus * (2 * a.immediate(y) - a.surplus), atol=1e-12)
    np.testing.assert_allclose(b.immediate(1 - y), a.immediate(y), atol=1e-12)
    assert (a.surplus == 0).any() and (a.surplus > 0).any()


def test_zero_fees_and_invalid_quotes():
    path = price_path([[0.45, 0.6]], [0.5], costs=PaperCosts(rate=0))
    np.testing.assert_allclose(path.attribution([0])[:, 1], 0)
    for pair in ([0.3, 0.6], [1, 0], [np.nan, 0.5]):
        with pytest.raises(ValueError):
            price_path([pair], [0.7])
    with pytest.raises(ValueError):
        path.immediate([1.2])
