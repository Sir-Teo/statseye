"""Two ordered forecasts, linked without changing either marginal (fit extra)."""

from dataclasses import dataclass
from math import isfinite

import numpy as np


def ranks(start, prob, bins=6):
    """Fractional bin membership of each observed probability interval."""
    start, p = np.broadcast_arrays(np.asarray(start, dtype=float), np.asarray(prob, dtype=float))
    if (
        type(bins) is not int
        or bins < 2
        or not np.isfinite(start).all()
        or not np.isfinite(p).all()
        or (start < -1e-12).any()
        or (p <= 0).any()
        or (start + p > 1 + 1e-10).any()
    ):
        raise ValueError("invalid rank interval")
    with np.errstate(over="ignore"):
        f = np.clip((np.linspace(0, 1, bins + 1) - start[..., None]) / p[..., None], 0, 1)
    f[..., 0] = 0
    f[..., -1] = 1
    return np.diff(f, axis=-1)


def _portions(p, bins):
    p = np.asarray(p, dtype=float)
    if (
        p.ndim != 1
        or len(p) == 0
        or (p < 0).any()
        or not np.isclose(p.sum(), 1, atol=1e-10, rtol=0)
    ):
        raise ValueError("invalid marginal probabilities")
    left = p.cumsum() - p
    result = np.zeros((len(p), bins))
    ok = p > 0
    result[ok] = p[ok, None] * ranks(left[ok], p[ok], bins)
    return result


class RankCopula:
    """Use one instance per oriented pair of forecast streams.

    The caller supplies the original forecast ranks only when both outcomes
    are available. The state is independent of both outcome cardinalities.
    """

    def __init__(self, bins=6, prior=500.0):
        if (
            type(bins) is not int
            or bins < 2
            or not np.isfinite(prior)
            or prior <= 0
            or prior / bins**2 == 0
        ):
            raise ValueError("invalid copula prior")
        self._n = bins
        self._counts = np.full((bins, bins), prior / bins**2)
        self._density = None

    def learn(self, left, right, weight=1.0):
        """Update from aligned batches of rank memberships returned by ranks()."""
        x, y = [np.atleast_2d(np.asarray(v, dtype=float)) for v in (left, right)]
        if (
            x.ndim != 2
            or x.shape != y.shape
            or x.shape[1] != self._n
            or any(
                (v < 0).any() or not np.allclose(v.sum(1), 1, atol=1e-10, rtol=0) for v in (x, y)
            )
        ):
            raise ValueError("invalid paired ranks")
        w = np.broadcast_to(np.asarray(weight, dtype=float), (len(x),))
        if not np.isfinite(w).all() or (w < 0).any():
            raise ValueError("invalid weight")
        counts = self._counts + x.T @ (y * w[:, None])
        if not np.isfinite(counts).all():
            raise ValueError("count overflow")
        self._counts = counts
        self._density = None

    @property
    def density(self):
        """Return the fitted likelihood ratios relative to independence."""
        if self._density is None:
            a = self._counts.copy()
            for _ in range(1000):
                a /= a.mean(axis=1, keepdims=True)
                a /= a.mean(axis=0, keepdims=True)
                if np.max(abs(a.mean(1) - 1)) < 1e-12:
                    self._density = a
                    break
            else:
                raise ArithmeticError("copula normalization did not converge")
        return self._density.copy()

    def joint(self, left, right):
        """Return a matrix of outcomes in left and right marginal order."""
        return _portions(left, self._n) @ self.density @ _portions(right, self._n).T

    def both(self, left, right):
        """Probability that both upper tails occur, given their separate chances."""
        a, b = np.broadcast_arrays(np.asarray(left, dtype=float), np.asarray(right, dtype=float))
        if not (
            np.isfinite(a).all()
            and np.isfinite(b).all()
            and np.all((a >= 0) & (a <= 1) & (b >= 0) & (b <= 1))
        ):
            raise ValueError("invalid tail probabilities")

        def parts(v):
            return np.clip(v[..., None] * self._n - np.arange(self._n)[::-1], 0, 1) / self._n

        return ((parts(a) @ self.density) * parts(b)).sum(-1)


@dataclass(frozen=True, slots=True)
class BinaryJoint:
    """A full two-event table, with outcomes in false/true order."""

    neither: float
    right_only: float
    left_only: float
    both: float

    def __post_init__(self):
        p = (self.neither, self.right_only, self.left_only, self.both)
        if any(not isfinite(v) or v < 0 or v > 1 for v in p) or abs(sum(p) - 1) > 1e-12:
            raise ValueError("invalid binary outcome table")

    @property
    def marginals(self):
        return self.left_only + self.both, self.right_only + self.both

    @classmethod
    def implication(cls, left: float, right: float, *, repair=False):
        """Left success requires right success. Optionally pool conflicting marginals."""
        if not 0 <= left <= 1 or not 0 <= right <= 1:
            raise ValueError("expected two probabilities")
        if left > right:
            if not repair:
                raise ValueError("inconsistent probabilities for implication")
            left = right = (left + right) / 2
        return cls(1 - right, right - left, 0.0, left)

    def probability(self, left: bool, right: bool):
        if left:
            return self.both if right else self.left_only
        return self.right_only if right else self.neither
