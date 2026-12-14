import numpy as np

from research.pairs.grade import fit, mix
from research.pairs.tilt import replay


def test_release_only_and_switching_direction():
    n = 80
    week = np.repeat([0, 10, 20, 30], n)
    ready = week + 5
    mass = {
        "workload": np.full(4 * n, 0.2),
        "narrow": np.repeat([0.4, 0.01, 0.01, 0.01], n),
        "wide": np.repeat([0.1, 0.8, 0.8, 0.8], n),
    }
    w = fit(mass, week, ready)
    assert w["adaptive"][0] == 0 and -1 <= w["adaptive"][n] < 0
    assert w["adaptive"][-1] > 0
    a = mix(mass, w)
    assert np.all((a > 0) & (a <= 1))
    np.testing.assert_allclose(mix({k: v[:, None] for k, v in mass.items()}, w)[:, 0], a)


def test_cold_start_and_out_of_order_feedback():
    p = np.tile([0.2, 0.6, 0.2], (5, 1))
    t = np.array([0, 0, 2, 2, 5])
    ready = np.array([4, 2, 3, 5, 6])
    y = np.array([2, 2, 0, 0, 2])
    normal = replay(p, y, t, ready)
    y[0] = 0
    altered = replay(p, y, t, ready)
    for k, v in normal.items():
        np.testing.assert_array_equal(v[:2], p[:2])
        np.testing.assert_array_equal(v[:4], altered[k][:4])
    assert not np.array_equal(normal["tilt"][-1], altered["tilt"][-1])
