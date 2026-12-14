import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.dependence import information_forest, pairwise_space
from statseye.events import BinarySpace, patterns


def test_forest_selects_stronger_links_and_disconnected_node():
    p = [0.5, 0.5, 0.5, 0.7]
    links = [(2, 0, 0.25), (1, 2, 0.1), (0, 1, 0.42)]
    f, kept = information_forest(p, links)
    assert kept == ((0, 1, 0.42), (1, 2, 0.1))
    np.testing.assert_allclose(f.marginal(), p)
    np.testing.assert_allclose(f.mass, information_forest(p, reversed(links))[0].mass)
    bits = patterns(4)
    assert f.mass[bits[:, 3] & bits[:, 2]].sum() == pytest.approx(0.35)


def test_forest_includes_perfect_negative_dependence():
    f, _ = information_forest([0.25, 0.75], [(0, 1, 0.0)])
    np.testing.assert_allclose(f.mass, [0, 0.25, 0.75, 0])


def test_pairwise_soft_moment_stationarity():
    p = np.array([0.4, 0.7, 0.35])
    links = [(0, 1, 0.34), (0, 2, 0.08), (1, 2, 0.24)]
    f = pairwise_space(p, links)
    r = patterns(3) - p
    x = np.column_stack([r] + [r[:, i] * r[:, j] - (both - p[i] * p[j]) for i, j, both in links])
    penalty = np.array([0.001] * 3 + [0.01] * 3)
    beta = -(f.mass @ x) / penalty
    prior = BinarySpace.forest(p).mass
    raw = prior * np.exp(x @ beta)
    np.testing.assert_allclose(f.mass, raw / raw.sum(), atol=2e-6)


def test_incompatible_goals_do_not_create_impossible_mass():
    f = pairwise_space([0.01, 0.99], [(0, 1, 0.005)], support=[True, True, False, True])
    assert f.mass[2] == 0
    assert f.marginal()[1] <= f.marginal()[0]
    assert f.mass.sum() == pytest.approx(1.0)


@pytest.mark.parametrize(
    "links",
    [
        [(1, 0, 0.3), (0, 1, 0.3)],
        [(0, 2, 0.3)],
        [(0, 0, 0.2)],
        [(0, 1, 0.8)],
        [(0, 1, float("nan"))],
    ],
)
def test_reject_inconsistent_edges(links):
    for method in (information_forest, pairwise_space):
        with pytest.raises(ValueError):
            method([0.5, 0.5], links)


def test_probability_bounds():
    from statseye.dependence import intersection_bounds

    intervals = [(0.6, 0.7), (0.8, 0.9), (0.75, 0.96)]
    assert intersection_bounds(intervals) == pytest.approx((0.15, 0.7))
    assert intersection_bounds(intervals, independent=True) == pytest.approx((0.36, 0.6048))
    for bad in [[], [(0.7, 0.6)], [(0.0, 2.0)], [(0.0, float("nan"))]]:
        with pytest.raises(ValueError):
            intersection_bounds(bad)
