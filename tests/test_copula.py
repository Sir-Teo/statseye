import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.copula import BinaryJoint, RankCopula, ranks


def test_uniform_start_and_fractional_ranks():
    q = RankCopula(4)
    np.testing.assert_allclose(ranks(0.125, 0.5, 4), [0.25, 0.5, 0.25, 0])
    p = [0.3, 0.4, 0.3]
    v = [0.2, 0, 0.8]
    np.testing.assert_allclose(q.joint(p, v), np.outer(p, v))
    assert q.both(0.2, 0.4) == pytest.approx(0.08)


def test_fit_preserves_different_discrete_marginals():
    m = RankCopula(4, prior=10)
    x = ranks([0.1, 0.2, 0.75], [0.2, 0.1, 0.25], 4)
    y = ranks([0, 0.2, 0.65], [0.1, 0.2, 0.35], 4)
    m.learn(x, y, [1, 2, 3])
    p = [0.3, 0.5, 0.2]
    q = [0.1, 0.7, 0, 0.2]
    a = m.joint(p, q)
    np.testing.assert_allclose(a.sum(0), q, atol=1e-11)
    np.testing.assert_allclose(a.sum(1), p, atol=1e-11)
    assert a[2, 3] == pytest.approx(m.both(0.2, 0.2))
    assert a[2, 3] > 0.04
    np.testing.assert_allclose(m.both([1, 0], [0.4, 1]), [0.4, 0])
    m.density[:] = 0
    np.testing.assert_equal(m.joint(p, q), a)


@pytest.mark.parametrize("left,right", [(1.1, 0.5), (-0.1, 0.1), (0.8, 0.4), (0.1, 0.0)])
def test_bad_ranks(left, right):
    with pytest.raises(ValueError):
        ranks(left, right)


def test_implication_preserves_feasible_inputs_and_rejects_conflicts():
    q = BinaryJoint.implication(0.3, 0.6)
    assert q.marginals == (0.3, 0.6)
    assert q.probability(True, False) == 0
    with pytest.raises(ValueError):
        BinaryJoint.implication(0.8, 0.6)
    r = BinaryJoint.implication(0.8, 0.6, repair=True)
    assert r.marginals == (0.7, 0.7)
    assert r.left_only == r.right_only == 0
