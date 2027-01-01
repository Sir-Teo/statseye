import numpy as np
import pytest

from statseye_lab.exposure import ExposureBridge, tilt_workloads


def test_discrete_coupling_preserves_both_forecasts_and_monotonicity():
    rng = np.random.default_rng(364)
    p = rng.dirichlet(np.ones(12), size=50)
    q = rng.dirichlet(np.ones(26), size=50)
    seen = rng.integers(0, 16, 50)
    bridge = ExposureBridge(p, q, seen, unit=2)
    joint = bridge.conditional * p[:, :, None]
    np.testing.assert_allclose(joint.sum(1), q, atol=2e-11, rtol=0)
    np.testing.assert_allclose(joint.sum(2), p, atol=2e-11, rtol=0)
    np.testing.assert_allclose(bridge.change(p), q, atol=2e-11, rtol=0)
    np.testing.assert_allclose(bridge.at_most(np.full(50, 11)), q, atol=2e-11, rtol=0)
    np.testing.assert_allclose(bridge.given(np.zeros(50, int)), bridge.at_most(np.zeros(50, int)))
    assert (np.diff(bridge.conditional.cumsum(2), axis=1) <= 1e-10).all()
    assert np.all(bridge.given(np.full(50, 11)) @ np.arange(26) > q @ np.arange(26))


def test_condition_vs_replacement_and_closed_form_odds_ratio():
    b = ExposureBridge([[0.5, 0.5]], [[0.5, 0.5]], [0], unit=1, padding=1, independent=0)
    joint = b.conditional[0] / 2
    assert joint[0, 0] * joint[1, 1] / (joint[0, 1] * joint[1, 0]) == pytest.approx(2.0)
    np.testing.assert_allclose(b.change([[0, 1]]), b.given([1]))
    for key in [dict(independent=1), dict(strength=0)]:
        z = ExposureBridge([[0.5, 0.5]], [[0.25, 0.75]], [0], **key)
        np.testing.assert_allclose(z.given([0]), [[0.25, 0.75]])


def test_zero_and_invalid_workload_support():
    b = ExposureBridge([[0.0, 1.0, 0.0]], [[0.5, 0.5]], [0])
    np.testing.assert_allclose(b.given([1]), [[0.5, 0.5]])
    for fn, x in [
        (b.given, [0]),
        (b.given, [1.5]),
        (b.at_most, [0]),
        (b.change, [[0, 0, 1]]),
        (b.change, [[0, 1]]),
    ]:
        with pytest.raises(ValueError):
            fn(x)
    for key in [dict(unit=0), dict(strength=2), dict(independent=-0.1), dict(padding=np.nan)]:
        with pytest.raises(ValueError):
            ExposureBridge([[1.0, 0]], [[0.5, 0.5]], [1], **key)
    with pytest.raises(ValueError):
        ExposureBridge([[1.0, 0], [0.0, 1]], [[0.5, 0.5]], [0])


def test_tilt_hits_budget_and_preserves_relative_shape():
    p = np.array([[0.1, 0.2, 0.5, 0.2], [0.2, 0.6, 0.2, 0], [0, 0, 0.1, 0.9]])
    original = (p @ np.arange(4)).sum()
    np.testing.assert_allclose(tilt_workloads(p, original), p, rtol=0, atol=1e-12)
    for t in (2, 2.001, 4.9, 7.999, 8):
        q = tilt_workloads(p, t)
        assert (q @ np.arange(4)).sum() == pytest.approx(t, abs=1e-10)
        assert not q[p == 0].any()
        np.testing.assert_allclose(q.sum(1), 1)
        if 2 < t < 8:
            ratio = q[:2, :2] / p[:2, :2]
            assert ratio[0, 1] / ratio[0, 0] == pytest.approx(ratio[1, 1] / ratio[1, 0])
    for t in (-1, 0, 8.01, np.nan):
        with pytest.raises(ValueError):
            tilt_workloads(p, t)
