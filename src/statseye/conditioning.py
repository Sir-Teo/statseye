"""Linear updates from noisy related observations with explicit exclusions (fit extra)."""

from math import erfc, sqrt
from statistics import NormalDist

import numpy as np


def _array(x, shape):
    value = np.asarray(x, dtype=float)
    if value.shape != shape or not np.isfinite(value).all():
        raise ValueError("expected a finite array of compatible dimensions")
    return value


def stabilize(covariance):
    """Return a symmetric PSD working matrix and the magnitude of discarded eigenvalues."""
    k = np.asarray(covariance, dtype=float)
    if k.ndim != 2 or len(k) == 0:
        raise ValueError("expected a nonempty square matrix")
    k = _array(k, (len(k), len(k)))
    if not np.allclose(k, k.T, atol=1e-10, rtol=0) or (np.diag(k) < 0).any():
        raise ValueError("expected symmetric matrix with nonnegative diagonal")
    k = 0.5 * (k + k.T)
    s, u = np.linalg.eigh(k)
    dropped = float(-s[s < 0].sum())
    if dropped:
        k = (u * np.maximum(s, 0)) @ u.T
    return k, dropped


def _observations(observations, variance, n):
    q = np.asarray(observations, dtype=float)
    if q.shape != (n,) or ((q < 0) | (q > 1)).any():
        raise ValueError("expected one observation or NaN per coordinate")
    v = _array(np.broadcast_to(np.asarray(variance, dtype=float), (n,)), (n,))
    if (v <= 0).any():
        raise ValueError("positive observation variance required")
    return q, v


class RelatedForecast:
    """Predict bounded means from noisy observations of related quantities.

    The input covariance models deviations from the given prior. Observations
    are side information, never outcomes from the current event. The caller
    owns the as-of filter. No observation is used to predict itself.
    """

    def __init__(self, prior, covariance):
        p = np.asarray(prior, dtype=float)
        if p.ndim != 1 or not len(p) or not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
            raise ValueError("expected probabilities")
        self._p = p.copy()
        self._k, self.discarded = stabilize(_array(covariance, (len(p), len(p))))

    @property
    def covariance(self):
        """Return a copy of the working covariance after PSD repair."""
        return self._k.copy()

    def estimate(self, observations, variance, *, exclude=None):
        """Leave out each target and optionally a row-specific set of columns.

        NaN indicates a missing observation. A True at [i,j] prohibits the
        j-th observation when forecasting i. Strictly positive noise variance
        is required for each observation. Returned estimates need not form
        a mutually consistent joint distribution.
        """
        n = len(self._p)
        q, v = _observations(observations, variance, n)
        mask = np.eye(n, dtype=bool)
        if exclude is not None:
            prohibited = np.asarray(exclude)
            if prohibited.dtype != np.bool_ or prohibited.shape != (n, n):
                raise ValueError("expected square boolean exclusion mask")
            mask |= prohibited
        mask[:, np.isnan(q)] = True
        result = self._p.copy()
        groups = {}
        for i, row in enumerate(mask):
            groups.setdefault(row.tobytes(), []).append(i)
        for targets in groups.values():
            idx = np.flatnonzero(~mask[targets[0]])
            if not len(idx):
                continue
            system = self._k[np.ix_(idx, idx)].copy()
            system.flat[:: len(idx) + 1] += v[idx]
            beta = np.linalg.solve(system, q[idx] - self._p[idx])
            result[targets] += self._k[np.ix_(targets, idx)] @ beta
        return np.clip(result, 0, 1)


def location_scale(prior, stat, observations, variance, correlation, *, mode="all"):
    """Estimate probit survival offsets and slopes from noisy tail probabilities.

    Each row is one threshold. Integer stat indices address the correlation
    matrix. Return one (location, scale change) pair per statistic, including
    those with no thresholds. 'cross' omits all own-stat observations,
    'same' keeps only those, and 'all' includes every observed threshold.
    """
    if mode not in ("same", "cross", "all"):
        raise ValueError("unknown conditioning mode")
    corr, discarded = stabilize(correlation)
    if discarded > 1e-9 or not np.allclose(np.diag(corr), 1, rtol=0, atol=1e-9):
        raise ValueError("expected a positive semidefinite correlation matrix")
    m = len(corr)
    ids = np.asarray(stat)
    if (
        ids.ndim != 1
        or (ids.size and not np.issubdtype(ids.dtype, np.integer))
        or ((ids < 0) | (ids >= m)).any()
    ):
        raise ValueError("expected valid statistic indices")
    ids = ids.astype(np.intp)
    n = len(ids)
    p = _array(prior, (n,))
    if ((p < 0) | (p > 1)).any():
        raise ValueError("expected prior probabilities")
    q, v = _observations(observations, variance, n)
    available = np.isfinite(q)
    result = np.zeros((m, 2))
    if not available.any():
        return result
    z = np.array([NormalDist().inv_cdf(x) for x in np.clip(p, 1e-8, 1 - 1e-8)])
    g = np.exp(-0.5 * z * z) / np.sqrt(2 * np.pi)
    # Jacobian of Phi(location + (1 + scale) z) at zero shifts.
    design = np.zeros((n, m * 2))
    design[np.arange(n), ids] = g
    design[np.arange(n), m + ids] = g * z
    cov = np.eye(2 * m) * 0.25
    cov[:m, :m] = corr
    for j in range(m):
        keep = (
            available
            if mode == "all"
            else available & ((ids == j) if mode == "same" else (ids != j))
        )
        if not keep.any():
            continue
        rows = design[keep]
        cross = cov @ rows.T
        beta = cross @ np.linalg.solve(rows @ cross + np.diag(v[keep]), q[keep] - p[keep])
        if mode == "all":
            result[:] = beta.reshape(2, m).T
            break
        result[j] = beta[j], beta[m + j]
    return np.clip(result, [-2, -0.5], [2, 0.5])


def adjust_mass(mass, location, scale, *, retain=0.05):
    """Map a discrete ordered distribution through a shifted probit survival.

    Positive location moves mass toward higher values. Positive scale
    steepens the survival curve. Keep a fraction of the original mass
    to protect against overconfidence. Structural zeros remain zero.
    """
    p = np.asarray(mass, dtype=float)
    if (
        p.ndim != 1
        or not len(p)
        or (p < 0).any()
        or not np.isclose(p.sum(), 1.0, atol=1e-10, rtol=0)
    ):
        raise ValueError("expected a normalized mass vector")
    location, scale, retain = _array([location, scale, retain], (3,))
    if scale <= -1 or not 0 <= retain <= 1:
        raise ValueError("invalid slope or retained fraction")
    if (location == scale == 0) or retain == 1:
        return p.copy()
    use = p > 0
    s = np.clip(p[use][::-1].cumsum()[::-1][1:], 0.0, 1.0)
    normal = NormalDist()
    for i, value in enumerate(s):
        if 0 < value < 1:
            z = (1 + scale) * normal.inv_cdf(value) + location
            s[i] = 0.5 * erfc(-z / sqrt(2))
    result = p * retain
    result[use] += (1 - retain) * (-np.diff(np.r_[1.0, s, 0.0]))
    return result


def rank_sum(anchor, related):
    """Return the distribution of a sum of nonnegative integer counts.

    Each (mass, density) pair describes a second variable's marginal and
    rank density against the anchor. Density rows index the anchor, and
    all row and column means must equal one. Assume conditional independence
    given the anchor rank bin. No truncation or simulation is used.
    """
    from .copula import _portions

    related = list(related)
    if not related:
        raise ValueError("expected at least one related distribution")
    first = np.asarray(related[0][1])
    if first.ndim != 2 or len(first) < 2:
        raise ValueError("expected a square rank density with two or more bins")
    n = len(first)
    mixture = _portions(anchor, n).T
    for mass, weights in related:
        density = _array(weights, (n, n))
        if (density < 0).any() or any(
            not np.allclose(density.mean(axis), 1, atol=1e-10, rtol=0) for axis in (0, 1)
        ):
            raise ValueError("expected a nonnegative rank density with uniform marginals")
        conditional = density @ _portions(mass, n).T
        mixture = np.stack([np.convolve(x, y) for x, y in zip(mixture, conditional, strict=True)])
    total = mixture.sum(0)
    return total / total.sum()
