from itertools import combinations, product

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.events import BinarySpace, basketball_support, patterns


def test_exhaustive_integer_support_including_missing_stats():
    strikes = dict(pra=6, ast=2, pts=4, reb=3, fg3m=2)
    examples = []
    for pts, reb, ast in product(range(7), repeat=3):
        for fg3m in range(pts // 3 + 1):
            examples.append([pts + reb + ast, ast, pts, reb, fg3m])
    hits = np.array(examples) >= list(strikes.values())
    for size in range(1, 6):
        for ix in combinations(range(5), size):
            legal = np.zeros(1 << size, bool)
            legal[hits[:, ix] @ (2 ** np.arange(size))] = True
            spec = {list(strikes)[i]: list(strikes.values())[i] for i in ix}
            np.testing.assert_array_equal(basketball_support(spec), legal)


def test_forest_preserves_joints_and_components():
    p = [0.4, 0.3, 0.5, 0.6, 0.15]
    edges = [(1, 0, 0.2), (3, 2, 0.2), (1, 3, 0.12)]
    space = BinarySpace.forest(p, edges)
    bits = patterns(5)
    np.testing.assert_allclose(space.marginal(), p)
    for i, j, u in edges:
        assert space.mass[bits[:, i] & bits[:, j]].sum() == pytest.approx(u)
    assert space.mass[bits[:, 0] & bits[:, 4]].sum() == pytest.approx(0.4 * 0.15)
    with pytest.raises(ValueError, match="cyclic"):
        BinarySpace.forest(p, edges + [(0, 2, 0.2)])
    with pytest.raises(ValueError, match="inconsistent"):
        BinarySpace.forest(p, [(0, 2, 0.42)])


def test_rare_correlated_pair_survives_underflow():
    q = BinarySpace.forest([1e-230, 1e-230], [(0, 1, 1e-230)])
    assert q.mass[3] == 1e-230


def test_soft_projection_first_order_equations_and_exclusions():
    q = BinarySpace.forest([0.5, 0.4], [(0, 1, 0.3)])
    p = q.project([0.8, None])
    mean = p.marginal()
    # The unobserved variable's conditional distribution should be invariant.
    assert mean[1] == pytest.approx(0.6 * mean[0] + 0.2 * (1 - mean[0]))
    assert mean[0] + 0.01 * np.log(mean[0] / (1 - mean[0])) == pytest.approx(0.8, abs=1e-8)
    assert q.leave_one_out([0.1, 0.8])[0] == q.leave_one_out([0.9, 0.8])[0]
    assert q.project([None, np.nan]) is q
    limited = q.restrict([True, False, False, True]).project([0, 1])
    assert limited.mass[1] == limited.mass[2] == 0
    assert limited.marginal()[0] == limited.marginal()[1]


@pytest.mark.parametrize("spec", [{}, {"pts": True}, {"reb": 0}, {"xyz": 1}, {"pra": 1.5}])
def test_unsupported_strikes(spec):
    with pytest.raises(ValueError):
        basketball_support(spec)


def test_invalid_spaces():
    for n in [0, 13, 2.0]:
        with pytest.raises(ValueError):
            patterns(n)
    for p in [[0, 0.99], [1, 0, 0], [float("nan"), 0.1], [-0.1, 1.1]]:
        with pytest.raises(ValueError):
            BinarySpace(p)
    q = BinarySpace.forest([0.2])
    for targets in [[0.8, 1], [float("inf")], [-0.1]]:
        with pytest.raises(ValueError):
            q.leave_one_out(targets)
    with pytest.raises(ValueError):
        q.restrict([False, False])
    with pytest.raises(ValueError):
        q.project([0.5], penalty=0)
