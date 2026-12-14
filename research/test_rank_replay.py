import numpy as np

from research.calibration.common import replay
from research.calibration.transfer import expanding
from research.uncertainty.replay import replay as scales
from research.universal.data import RULES


def test_same_time_and_unreleased():
    cut = np.array([1, 1, 2, 3])
    release = np.array([3, np.inf, 4, 5])
    p = np.tile([0.5, 0.5], (len(cut), 1))
    q, _ = replay(p, np.array([0, 1, 0, 1]), cut, release)
    np.testing.assert_array_equal(p[:3], q[:3])
    assert q[3, 0] > 0.5
    other, _ = replay(p, np.array([0, 0, 1, 0]), cut, release)
    np.testing.assert_array_equal(other, q)


def test_expanding_matches_issue_and_settle():
    d = dict(
        league="D1",
        x=np.array([0.5, 0.4, 0.2, 0.1]),
        cut=np.array([1, 2, 2, 6]),
        ready=np.array([4, 3, 7, 9]),
        year=[2026] * 4,
        ids=list("abcd"),
        sides=[("a", "b")] * 4,
        margin=np.array([1, 0, 1, -1]),
    )
    np.testing.assert_allclose(expanding(d, RULES["D1"].scale), scales(d)[0][:, 0])
