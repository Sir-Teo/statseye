from dataclasses import asdict

import numpy as np
import pytest

from statseye.sharing import SharedRidge
from statseye_lab.support import FeatureRange


def test_incremental_feature_limits_and_prediction_modes():
    x = np.array([[1, 1, 0], [2, 1, 0], [3, 1, 0]])
    limits = FeatureRange.fit(x[:2]).merge(FeatureRange.fit(x[2:]))
    assert limits == FeatureRange.fit(x) == FeatureRange(**asdict(limits))
    test = np.array([[4, 0, 1], [-1, 1, 0]])
    np.testing.assert_array_equal(limits.transform(test), [[4, 1, 0], [-1, 1, 0]])
    np.testing.assert_array_equal(limits.transform(test, mode="clip"), [[3, 1, 0], [1, 1, 0]])
    np.testing.assert_array_equal(test, [[4, 0, 1], [-1, 1, 0]])
    np.testing.assert_array_equal(limits.transform(x), x)


def test_constant_feature_guard_rejects_spurious_domain_effect():
    m = SharedRidge(1)
    m.update("train", [[0], [1], [2]], [0, 1, 2])
    x = [[1], [1]]
    m.update("limited", x, [0, 1])
    fit = m.freeze(penalty=1, coupling=2)["limited"]
    assert abs(fit.predict([[0]])[0] - 0.5) > 1
    np.testing.assert_allclose(fit.predict(FeatureRange.fit(x).transform([[0], [1], [2]])), 0.5)


def test_invalid_support_data_and_broadcasts():
    s = FeatureRange.fit([[1], [2]])
    for x in ([], [[]], [[np.inf]], [[np.nan]], [2]):
        with pytest.raises(ValueError):
            FeatureRange.fit(x)
    with pytest.raises(ValueError):
        s.transform([[1, 2]])
    with pytest.raises(ValueError):
        s.transform([[1]], mode="other")
    with pytest.raises(ValueError):
        s.merge(FeatureRange.fit([[1, 2]]))
    with pytest.raises(ValueError):
        FeatureRange((3,), (1,))
