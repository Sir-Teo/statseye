from types import SimpleNamespace

import numpy as np
import pytest

from statseye.count_forest import CountForest
from statseye.remainder import Remainder


def trained():
    def split(j, threshold):
        tree = SimpleNamespace(
            feature=np.array([j, -2, -2]),
            threshold=np.array([threshold, -2.0, -2.0]),
            children_left=np.array([1, -1, -1]),
            children_right=np.array([2, -1, -1]),
        )
        return SimpleNamespace(tree_=tree)

    return SimpleNamespace(n_features_in_=2, estimators_=[split(0, 1.0), split(1, 3.0)])


def test_round_trip_and_corrections(tmp_path):
    cells = [[1, 2], [2, 2], [2, 1], [1, 2]]
    y = [0, 3, 1, 4]
    seen = [1, 1, 2, 1]
    model = CountForest.export(trained(), cells, seen, y, size=5)
    path = tmp_path / "model.npz"
    np.savez_compressed(path, **model.arrays())
    with np.load(path, allow_pickle=False) as f:
        restored = CountForest(**dict(f))
    ref = Remainder(5)
    ref.update(cells, seen, y)
    x = [[1.0, 4], [1.0 + 1e-10, 2], [1.01, 3], [2, 6]]
    expected = ref.predict([[1, 2], [1, 1], [2, 1], [2, 2]], [0, 1, 2, 4])
    np.testing.assert_array_equal(restored.predict(x, [0, 1, 2, 4]), expected)
    assert restored.predict(np.empty((0, 2)), np.array([], int)).shape == (0, 5)
    with pytest.raises(ValueError):
        restored.arrays()["left"][0] = 0


def test_empty_groups_and_input_errors():
    m = CountForest.export(trained(), [[2, 2]], [1], [2], size=3)
    with pytest.raises(ValueError, match="no released"):
        m.predict([[1.0, 1.0]], [0])
    q = m.predict([[0, 0], [2, 0]], [2, 0], fallback=[[0.5, 0, 0.5], [1, 0, 0]])
    np.testing.assert_allclose(q, [[0.5, 0, 0.5], [0, 1, 0]])
    for x in ([[np.nan, 1]], [[np.inf, 0]], [[1]], [3, 1]):
        with pytest.raises(ValueError):
            m.predict(x, [1])
    for bad in ([[0, 2]], [[2, 3]], [[2]], [[2.0, 1.0]]):
        with pytest.raises(ValueError):
            CountForest.export(trained(), bad, [1], [2], size=3)


def test_invalid_graph_and_histograms():
    a = CountForest.export(trained(), [[1, 2]], [0], [2], size=4).arrays()
    for key, idx, val in [
        ("schema", 0, 9),
        ("roots", 1, 2),
        ("feature", 0, 3),
        ("left", 0, 0),
        ("left", 0, 2),
        ("right", 0, 5),
        ("leaf", 1, 2),
        ("threshold", 0, np.nan),
        ("counts", (0, 0), -1),
    ]:
        v = a[key].copy()
        v[idx] = val
        with pytest.raises(ValueError):
            CountForest(**(a | {key: v}))
