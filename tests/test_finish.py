import numpy as np
import pytest

from statseye.finish import Finish, tilted


def test_finish_reflects_leads_and_scores_and_preserves_laws():
    model = Finish(4, 2, prior=2)
    model.update([1, 2, 0], [0, 2, 2], [1, 0, 3])
    m = np.arange(-4, 5)
    joint = model.joint(m)
    np.testing.assert_allclose(joint, joint[::-1].transpose(0, 2, 1))
    np.testing.assert_allclose(joint.sum((1, 2)), 1.0)
    np.testing.assert_array_equal(joint[0], joint[2])
    delta, total, tie = model.distributions(m)
    a, b = np.indices((5, 5))
    for i, lead in enumerate(m):
        for k in range(9):
            assert delta[i, k] == pytest.approx(joint[i][a - b == k - 4].sum())
            assert total[i, k] == pytest.approx(joint[i][a + b == k].sum())
        if abs(lead) < 2:
            assert tie[i] == pytest.approx(delta[i, 4 - lead])
    joint[:] = 0
    assert model.joint([0]).sum() == pytest.approx(1)


def test_weight_and_venue_asymmetry():
    model = Finish(3, 2, prior=1, reflect=False)
    model.update([1, 1, -1], [2, 2, 0], [1, 1, 2])
    p = model.joint([1, -1, 0], conditional=False)
    conditional = model.joint([1, -1, 0])
    np.testing.assert_allclose(p[0], p[2])
    np.testing.assert_allclose(p[2], conditional[2])
    assert conditional[0, 2, 1] == pytest.approx((2 + p[0, 2, 1]) / 3)
    assert conditional[1, 0, 2] == pytest.approx((1 + p[1, 0, 2]) / 2)
    split = Finish(3, 2, prior=1, reflect=False)
    split.update([1], [2], [1])
    split.update([1, -1], [2, 0], [1, 2])
    np.testing.assert_array_equal(conditional, split.joint([1, -1, 0]))


@pytest.mark.parametrize(
    "args",
    [
        ([1], [5], [0]),
        ([0], [1], [-1]),
        ([np.nan], [0], [1]),
        ([1.5], [0], [1]),
        ([1, 2], [0], [1]),
    ],
)
def test_bad_training_batch_is_atomic(args):
    model = Finish(4, 2)
    with pytest.raises(ValueError):
        model.joint([0])
    model.update([0], [1], [2])
    prior = model.joint([0])
    with pytest.raises(ValueError):
        model.update(*args)
    np.testing.assert_array_equal(model.joint([0]), prior)


@pytest.mark.parametrize(
    "limit,cap,prior", [(0, 1, 2), (1, -1, 2), (1, 1, np.nan), (True, 1, 2), (1, 1, 0)]
)
def test_invalid_hyperparameters(limit, cap, prior):
    with pytest.raises(ValueError):
        Finish(limit, cap, prior=prior)


def test_a_table_is_tilted_to_faster_and_slower_sides():
    model = Finish(9, 2, reflect=False)
    rng = np.random.default_rng(3)
    model.update(np.zeros(400, int), rng.poisson(1.2, 400), rng.poisson(0.9, 400))
    table = model.joint([0], conditional=False)[0]
    a, b = np.indices(table.shape)
    told = tilted(table, 1.5, 0.7)
    assert told.sum() == pytest.approx(1) and (told > 0).all()
    assert (told * a).sum() == pytest.approx(1.5 * (table * a).sum(), rel=0.02)
    assert (told * b).sum() == pytest.approx(0.7 * (table * b).sum(), rel=0.02)
    # What was never seen stays as unlikely as it was.
    assert told[9, 9] == pytest.approx(table[9, 9], rel=1e-9)
    assert np.array_equal(tilted(table, 1, 1), table)
    assert np.allclose(tilted(table, 50, 1), tilted(table, 3, 1))
    empty = np.zeros((4, 4))
    empty[0, 0] = 1  # Nobody ever scored, so there is nothing to score more of.
    assert np.allclose(tilted(empty, 2, 2), empty)
    for bad in (0, -1, float("nan")):
        with pytest.raises(ValueError, match="positive"):
            tilted(table, bad, 1)
