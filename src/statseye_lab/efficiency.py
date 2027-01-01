"""Forecast successes at each possible workload with a separate conversion rate."""

from dataclasses import dataclass
from math import lgamma

import numpy as np

from statseye.offset import OddsUpdate
from statseye.remainder import _mass


def workload_joint(opportunities, rates):
    """Return P(N=n, K=k) for K|n ~ Binomial(n, rates[row,n]).

    Supply one whole rate curve per forecast. Integrate over the forecast
    workload, including zero, before evaluating success-only questions.
    Batch large inputs to bound memory at O(rows * support**2).
    """
    p = _mass(opportunities)
    r = np.asarray(rates, dtype=float)
    if r.shape != p.shape or not ((r >= 0) & (r <= 1)).all():
        raise ValueError("expected one valid rate for every workload")
    n, k = np.tril_indices(p.shape[1])
    logfac = np.array([lgamma(i + 1) for i in range(p.shape[1])])
    logchoose = logfac[n] - logfac[k] - logfac[n - k]
    q = r[:, n]
    with np.errstate(divide="ignore"):
        yes = np.log(q)
        no = np.log1p(-q)
    yes[:, k == 0] = 0
    no[:, n == k] = 0
    joint = np.zeros((*p.shape, p.shape[1]))
    joint[:, n, k] = p[:, n] * np.exp(logchoose + k * yes + (n - k) * no)
    return joint


def _design(opportunities, successes, prior):
    p, direct = map(_mass, (opportunities, successes))
    rate = np.asarray(prior, dtype=float)
    if direct.shape != p.shape or rate.shape != (len(p),) or not ((rate > 0) & (rate < 1)).all():
        raise ValueError("expected aligned distributions and interior rates")
    grid = np.arange(p.shape[1])
    mu = p @ grid
    sd = np.sqrt(np.maximum(p @ (grid**2) - mu**2, 1))
    z = ((grid - mu[:, None]) / sd[:, None]).clip(-3, 3)

    def logit(v):
        return np.log(v) - np.log1p(-v)

    base = logit(rate)
    ratio = np.divide(direct @ grid, mu, out=rate.copy(), where=mu > 0)
    expected = logit(ratio.clip(0.01, 0.99))
    return rate, np.column_stack((np.ones(len(rate)), base, expected - base)), z


@dataclass(frozen=True, slots=True)
class WorkloadAdjustment:
    """Regularized update to historical conversion rates for each possible count."""

    update: OddsUpdate

    def __post_init__(self):
        if not isinstance(self.update, OddsUpdate) or len(self.update.slopes) not in (3, 4):
            raise ValueError("expected three or four conversion coefficients")

    @classmethod
    def fit(cls, opportunities, successes, prior, attempts, made, *, varying=True, penalty=10.0):
        """Use frozen out-of-sample inputs with released counts only.

        Each observed opportunity has one vote. Zero attempts give no
        conversion evidence. Set varying=False for a constant-rate control.
        """
        rate, x, z = _design(opportunities, successes, prior)
        a, b = map(np.asarray, (attempts, made))
        if (
            any(v.dtype.kind not in "iu" or v.shape != rate.shape for v in (a, b))
            or not ((a >= 0) & (a < z.shape[1]) & (b >= 0) & (b <= a)).all()
        ):
            raise ValueError("expected supported counts with successes bounded by attempts")
        a = a.astype(np.intp)
        rows = np.repeat(np.arange(len(a)), a)
        start = np.repeat(a.cumsum() - a, a)
        labels = np.arange(len(rows)) - start < b[rows]
        if varying:
            x = np.column_stack((x, z[np.arange(len(a)), a]))
        return cls(OddsUpdate.fit(rate[rows], x[rows], labels, penalty=penalty))

    def rates(self, opportunities, successes, prior):
        """Return one rate per possible attempt count, using forecast inputs alone."""
        rate, x, z = _design(opportunities, successes, prior)
        grid = np.repeat(x, z.shape[1], axis=0)
        if len(self.update.slopes) == 4:
            grid = np.column_stack((grid, z.ravel()))
        return self.update.predict(np.repeat(rate, z.shape[1]), grid).reshape(z.shape)
