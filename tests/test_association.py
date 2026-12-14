import numpy as np
import pytest

from statseye.association import JointMixture, binary_joint


def test_probabilities_and_log_odds_are_preserved():
    rng = np.random.default_rng(293)
    p, q = rng.uniform(0.001, 0.999, (2, 1000))
    z = rng.uniform(-6, 6, len(p))
    table = binary_joint(p, q, z)
    np.testing.assert_allclose(table.sum((1, 2)), 1, atol=1e-14)
    np.testing.assert_allclose(table[:, 1].sum(1), p, atol=1e-14)
    np.testing.assert_allclose(table[:, :, 1].sum(1), q, atol=1e-14)
    assert (table > 0).all()
    logs = np.log(table)
    np.testing.assert_allclose(
        logs[:, 1, 1] + logs[:, 0, 0] - logs[:, 1, 0] - logs[:, 0, 1], z, atol=1e-10
    )


def test_independence_broadcast_and_degenerate_support():
    p = np.linspace(0, 1, 11)[:, None]
    q = np.linspace(0, 1, 5)
    table = binary_joint(p, q, 0)
    np.testing.assert_allclose(table[:, :, 1, 1], p * q, atol=1e-15)
    np.testing.assert_allclose(binary_joint(0, 0.3, 100), [[0.7, 0.3], [0, 0]])
    np.testing.assert_allclose(binary_joint(1, 0.25, -100), [[0, 0], [0.75, 0.25]])
    assert binary_joint(1, 1e-25, 0)[1, 1] == 1e-25
    a = binary_joint(0.5, 0.5, [-1e3, 0, 1e3])
    np.testing.assert_allclose(a[:, 1, 1], [0, 0.25, 0.5], atol=1e-15)


@pytest.mark.parametrize("bad", [(np.nan, 0.2, 1), (0.2, -1, 0), (1.1, 0, 0), (0.2, 0.5, np.inf)])
def test_reject_bad_parameters(bad):
    with pytest.raises(ValueError):
        binary_joint(*bad)


def test_sequential_evidence_and_marginal_preservation():
    odds = np.array([-1.0, 0.0, 1.0])
    p = np.array([0.6, 0.7, 0.4])
    q = np.array([0.3, 0.45, 0.7])
    v = binary_joint(p[:, None], q[:, None], odds)
    model = JointMixture(3)
    np.testing.assert_allclose(model.predict(v), v.mean(1))
    model.update(v[:2], [1, 0], [1, 1])
    w = v[0, :, 1, 1] * v[1, :, 0, 1]
    np.testing.assert_allclose(model.weights, w / w.sum())
    a = model.predict(v)
    np.testing.assert_allclose(a[:, 1].sum(1), p)
    np.testing.assert_allclose(a[:, :, 1].sum(1), q)
    sequential = JointMixture(3)
    sequential.update(v[:1], [True], [True])
    sequential.update(v[1:2], [False], [True])
    np.testing.assert_allclose(sequential.weights, model.weights)


def test_fit_validation_and_impossible_labels_leave_state_intact():
    v = binary_joint([0.0], 0.4, [0, 1])[None]
    m = JointMixture(2)
    with pytest.raises(ValueError, match="supports"):
        m.update(v, [1], [0])
    with pytest.raises(ValueError, match="binary"):
        m.update(v, [0], [0.5])
    with pytest.raises(ValueError, match="normalized"):
        m.predict(v * 2)
    with pytest.raises(ValueError, match="margins"):
        m.predict(binary_joint([0.3, 0.4], 0.5, 1)[None])
    with pytest.raises(ValueError):
        JointMixture(0)
    np.testing.assert_array_equal(m.weights, [0.5, 0.5])
