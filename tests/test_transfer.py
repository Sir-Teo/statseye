import numpy as np
import pytest

from statseye.transfer import transfer_replay


def test_domains_match_direct_refits_including_delayed_and_missing_feedback():
    rng = np.random.default_rng(24)
    x = rng.normal(size=(150, 5))
    x[:, -1] = 1
    domain = rng.choice(["A", "B", "C"], len(x))
    cut = rng.integers(0, 30, len(x))
    fit = cut // 3 * 3
    ready = cut + rng.integers(1, 10, len(x))
    y = rng.normal(size=len(x))
    y[::5] = np.nan
    seen = []
    for b in transfer_replay(x, domain, cut, ready, y, fit_at=fit, penalty=2):
        ids = b.indices
        assert (fit[ids] == b.boundary).all()
        seen.extend(ids)
        known = (ready <= b.boundary) & np.isfinite(y)
        for key in np.unique(domain):
            assert b.released[key] == np.sum(known & (domain == key))
            test = domain[ids] == key
            for name, mask in (
                ("local", domain == key),
                ("external", domain != key),
                ("pooled", True),
            ):
                train = known & mask
                actual = getattr(b, name)[test]
                if not train.any():
                    assert np.isnan(actual).all()
                    continue
                a, z = x[train], y[train]
                penalty = np.diag(np.sqrt(2 * np.maximum(a.var(axis=0), 1e-6)))
                beta = np.linalg.lstsq(
                    np.vstack([a - a.mean(0), penalty]),
                    np.r_[z - z.mean(), np.zeros(x.shape[1])],
                    rcond=None,
                )[0]
                expected = z.mean() + (x[ids[test]] - a.mean(0)) @ beta
                np.testing.assert_allclose(actual, expected, atol=1e-11, rtol=0)
    assert sorted(seen) == list(range(len(x)))


def test_other_domains_ignore_every_local_label():
    x = [[1], [2], [3], [4]]

    def last(y):
        return list(transfer_replay(x, [1, 2, 1, 2], [0, 1, 3, 3], [3, 2, 6, 6], y))[-1]

    a = last([0, 1, 1, 0])
    b = last([1, 1, 0, 1])
    assert a.released == {1: 1, 2: 1}
    assert a.external[0] == b.external[0] == 1
    assert a.local[0] == 0 and b.local[0] == 1
    assert a.external[1] == 0 and b.external[1] == 1


@pytest.mark.parametrize(
    "bad",
    [
        dict(features=[[np.nan]]),
        dict(domain=[1.1]),
        dict(issued=[0.5]),
        dict(available=[0]),
        dict(fit_at=[1]),
        dict(target=[np.inf]),
        dict(penalty=-1),
        dict(issued=[]),
    ],
)
def test_invalid_transfer_inputs(bad):
    args = dict(features=[[1]], domain=["nba"], issued=[0], available=[1], target=[1])
    with pytest.raises(ValueError):
        list(transfer_replay(**(args | bad)))
