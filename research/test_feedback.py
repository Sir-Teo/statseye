"""Point-in-time contracts for W18's additional forecast-error layer."""

import numpy as np
import pytest

from research.feedback.replay import DAY, features, online


def test_one_sided_roster_and_opponent_memory():
    # A's opening roster is available. B has no player rows in this sample.
    d = dict(
        event=np.array(list("111234")),
        team=np.array(list("AAACAA")),
        opponent=np.array(list("BBBBDB")),
        pid=np.array([1, 2, 3, 4, 1, 2]),
        ready=np.array([10, 10, 10, 25, 36, 47]),
    )
    cut = np.array([0, 0, 0, 10, 26, 40])
    release = np.where(d["pid"] == 3, np.inf, d["ready"])
    miss = np.column_stack(([1.0, 3.0, 80.0, 7.0, 4.0, 0.0], np.zeros(6)))
    x = features(d, miss, cut, release)
    assert x.shape == (6, 13)
    assert (x[:3, 1:] == 0).all()
    np.testing.assert_allclose(x[3, 9:], [2, 0, 0.4, 0])
    np.testing.assert_allclose(x[4, 1:5], [1, 0, 0.2, 0])
    np.testing.assert_allclose(x[4, 5:9], [2, 0, 0.4, 0])
    assert not x[4, 9:].any()
    np.testing.assert_allclose(x[5, 9:], [7, 0, 1.72, 0])
    np.testing.assert_allclose(x[5, 5:9], [4, 0, 1.12, 0])
    assert not features(
        d,
        miss,
        cut + np.array([0, 0, 0, 0, 0, 91 * DAY]),
        release + np.array([0, 0, 0, 0, 0, 91 * DAY]),
    )[-1, 1:].any()


def test_pending_releases_cannot_affect_equal_time_predictions():
    cut = np.array([1, 3, 3, 6, 7, 9])
    ready = np.array([3, 6, 8, 11, 12, 13])
    x = np.ones((len(cut), 1))
    g = np.tile(np.eye(3), (len(cut), 1, 1))
    h = np.ones_like(x) * np.array([1.0, -2.0, 0.0])
    specs = {"control": np.array([0])}

    def fit():
        v, n = online(cut, ready, x, g, h, specs, minimum=1)
        assert n == 3
        return v["control"]

    original = fit()
    assert not original[0].any()
    assert original[1, 0] > 0 and original[1, 1] < 0
    np.testing.assert_array_equal(original[1], original[2])
    h[2] = 100
    changed = fit()
    np.testing.assert_array_equal(original[:5], changed[:5])
    assert original[5, 0] != changed[5, 0]
    with pytest.raises(ValueError, match="release time"):
        online(cut, cut, x, g, h, specs, minimum=1)


def test_team_clock_cannot_leak_partial_results():
    d = dict(
        event=np.array(["x", "x"]),
        team=np.array(["a", "a"]),
        opponent=np.array(["b", "b"]),
        pid=np.array(["1", "2"]),
        ready=np.array([12, 12]),
    )
    with pytest.raises(ValueError, match="partial team release"):
        features(d, np.ones((2, 2)), np.array([1, 1]), np.array([12, 13]))
    with pytest.raises(ValueError, match="invalid opponent"):
        features(dict(d, opponent=d["team"]), np.ones((2, 2)), np.array([1, 1]), d["ready"])
