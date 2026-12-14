import numpy as np
import pytest

from statseye.residual import residual_replay


def test_weighted_replay_agrees_with_independent_refits():
    rng = np.random.default_rng(7104)
    x = rng.normal(size=(100, 4))
    base = rng.normal(size=100)
    y = rng.normal(size=100)
    t = rng.integers(0, 20, size=100)
    r = t + rng.integers(1, 7, size=100).astype(float)
    r[::7] = np.inf
    y[::7] = np.nan
    w = rng.random(100)
    w[::5] = 0
    seen = []
    for batch in residual_replay(x, t, r, base, y, penalty=2, weights=w):
        i = batch.indices
        at = t[i[0]]
        assert (t[i] == at).all()
        seen.extend(i)
        keep = r <= at
        assert batch.released == keep.sum()
        a = x[keep] * np.sqrt(w[keep, None])
        b = (y - base)[keep] * np.sqrt(w[keep])
        beta = np.linalg.lstsq(
            np.vstack([a, np.sqrt(2) * np.eye(4)]), np.r_[b, np.zeros(4)], rcond=None
        )[0]
        np.testing.assert_allclose(beta, batch.coefficients, atol=1e-13)
        np.testing.assert_allclose(batch.forecast, base[i] + x[i] @ beta, atol=1e-13)
        batch.coefficients[:] = np.nan
    np.testing.assert_array_equal(seen, np.argsort(t, kind="stable"))


def test_delayed_feedback_equal_issue_and_cap():
    def replay(value):
        return list(
            residual_replay(
                [[1], [1], [1], [1]],
                [1, 2, 2, 4],
                [2, 4, 5, 6],
                [0.5, 0.5, 0.99, 0.5],
                [1, value, 0, 1],
                penalty=1,
                max_change=0.08,
                bounds=(0, 1),
            )
        )

    a, b = replay(0), replay(1)
    assert [v.released for v in a] == [0, 1, 2]
    np.testing.assert_allclose(a[1].forecast, [0.58, 1])
    np.testing.assert_array_equal(a[1].forecast, b[1].forecast)
    assert a[2].forecast[0] != b[2].forecast[0]
    assert list(residual_replay(np.empty((0, 1)), [], [], [], [])) == []


@pytest.mark.parametrize(
    "override",
    [
        dict(features=[[]]),
        dict(features=[[np.nan]]),
        dict(issued=[np.inf]),
        dict(issued=[2**53 + 2], available=[np.inf]),
        dict(available=[1]),
        dict(available=[np.nan]),
        dict(target=[np.nan]),
        dict(baseline=[np.nan]),
        dict(bounds=(0, 0.1)),
        dict(weights=[-1]),
        dict(weights=[np.inf]),
        dict(max_change=-1),
        dict(penalty=0),
        dict(issued=[1, 2]),
    ],
)
def test_bad_streams(override):
    options = dict(features=[[1]], issued=[1], available=[2], baseline=[0.5], target=[1])
    with pytest.raises(ValueError):
        list(residual_replay(**(options | override)))
