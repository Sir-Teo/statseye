import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.restart.tails import anchor_counts


def test_project_then_reweight_without_crossing_rows():
    prior = np.array([[0.2, 0.3, 0.5], [0.6, 0.3, 0.1], [0.1, 0.1, 0.8]])
    p = anchor_counts(prior, [2, 0, 0], [2, 2, 1], [0.5, 0.9, 0.3])
    np.testing.assert_allclose(p, [[0.4, 0, 0.6], [0.6, 0.3, 0.1], [0.25, 0.25, 0.5]])
    np.testing.assert_array_equal(prior[1], p[1])
    np.testing.assert_allclose(
        anchor_counts(prior, [0], [1], [0], reserve=0.1)[0], [0.92, 0.03, 0.05]
    )
    np.testing.assert_array_equal(anchor_counts(prior, [], [], []), prior)


def test_unsupported_mass_and_invalid_inputs():
    prior = [[1, 0, 0]]
    for r, k, v in [
        ([0], [2], [0.1]),
        ([0], [0], [0.2]),
        ([1], [1], [0.2]),
        ([0, 0], [1, 1], [0, 0]),
        ([0], [1.5], [0]),
        ([0], [1], [np.nan]),
        ([0], [1], []),
        ([0], [3], [0]),
    ]:
        with pytest.raises(ValueError):
            anchor_counts(prior, r, k, v)
    with pytest.raises(ValueError):
        anchor_counts(prior, [], [], [], reserve=-1)
    np.testing.assert_array_equal(anchor_counts(prior, [0], [1], [0]), prior)


@given(st.integers(0, 9999))
def test_random_consistent_anchors_recovered_exactly(seed):
    rng = np.random.default_rng(seed)
    init, truth = rng.dirichlet(np.ones(12), size=(2, 7))
    rows, cols = np.where(rng.random((7, 11)) < 0.4)
    tail = truth[:, ::-1].cumsum(1)[:, ::-1]
    p = anchor_counts(init, rows, cols + 1, tail[rows, cols + 1])
    assert (p >= 0).all()
    np.testing.assert_allclose(p.sum(1), 1, rtol=0, atol=1e-14)
    np.testing.assert_allclose(
        p[:, ::-1].cumsum(1)[:, ::-1][rows, cols + 1], tail[rows, cols + 1], atol=1e-14
    )
