"""Mean-preserving variation of success counts given opportunities."""

from numbers import Real

import numpy as np

from statseye.remainder import _mass


def paired_joint(opportunities, rates, dependence):
    """Joint chances and successes with independent blocks of two trials.

    Within each pair the joint success probability moves from independence
    toward its lower (-1) or upper (+1) feasible bound. Each marginal rate
    stays fixed. This is a fraction of the feasible change, not Pearson rho.
    An unpaired final trial is independent. Grouping is a modeling device.
    Batch inputs to bound storage at O(batch * support**2).
    """
    p = _mass(opportunities)
    r = np.asarray(rates, dtype=float)
    if r.shape != p.shape or not ((r >= 0) & (r <= 1)).all():
        raise ValueError("expected one valid rate per workload")
    if (
        isinstance(dependence, bool)
        or not isinstance(dependence, Real)
        or not -1 <= dependence <= 1
    ):
        raise ValueError("dependence must be between -1 and 1")
    out = np.zeros((*p.shape, p.shape[1]))
    out[:, 0, 0] = p[:, 0]
    for n in range(1, p.shape[1]):
        q = r[:, n, None]
        miss = 1 - q
        delta = dependence * (q * miss if dependence >= 0 else np.minimum(q, miss) ** 2)
        a, b, d = miss**2 + delta, 2 * (miss * q - delta), q**2 + delta
        if n % 2:
            law = np.hstack((miss, q))
        else:
            law = np.ones_like(q)
        for _ in range(n // 2):
            new = np.zeros((len(p), law.shape[1] + 2))
            new[:, :-2] = a * law
            new[:, 1:-1] += b * law
            new[:, 2:] += d * law
            law = new
        out[:, n, : n + 1] = law * p[:, n, None]
    return out
