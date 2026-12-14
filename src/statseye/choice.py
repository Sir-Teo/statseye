"""Conditional logit with variable-size choice sets and optional log offsets (fit extra)."""

from dataclasses import dataclass

import numpy as np


def _inputs(sizes, features, offset):
    counts = np.asarray(sizes)
    x = np.asarray(features, dtype=float)
    if (
        counts.ndim != 1
        or not counts.size
        or counts.dtype.kind not in "iu"
        or x.ndim != 2
        or not x.size
        or not np.isfinite(x).all()
        or (counts < 1).any()
        or (counts > len(x)).any()
        or counts.sum() != len(x)
    ):
        raise ValueError("expected positive group sizes covering all finite feature rows")
    base = np.zeros(len(x)) if offset is None else np.asarray(offset, dtype=float)
    if base.shape != (len(x),) or not np.isfinite(base).all():
        raise ValueError("expected a finite log offset per alternative")
    starts = np.r_[0, np.cumsum(counts[:-1], dtype=np.int64)]
    group = np.repeat(np.arange(len(counts)), counts.astype(np.int64))
    return x, base, starts, group


def _log(scores, starts, group):
    if not np.isfinite(scores).all():
        raise ValueError("nonfinite utility")
    z = scores - np.maximum.reduceat(scores, starts)[group]
    return z - np.log(np.add.reduceat(np.exp(z), starts))[group]


@dataclass(frozen=True, slots=True)
class ConditionalChoice:
    """Choose one row per group. Group rows must be contiguous.

    A fixed log offset can encode an existing forecast. Remove impossible
    alternatives before calling. Feature scaling and release timing are
    caller responsibilities. A constant common to a group cancels out.
    """

    slopes: tuple[float, ...]

    def __post_init__(self):
        v = np.asarray(self.slopes, dtype=float)
        if v.ndim != 1 or not v.size or not np.isfinite(v).all():
            raise ValueError("expected finite coefficients")
        object.__setattr__(self, "slopes", tuple(v.tolist()))

    def log_probabilities(self, sizes, features, *, offset=None):
        x, base, starts, group = _inputs(sizes, features, offset)
        if x.shape[1] != len(self.slopes):
            raise ValueError("different feature count")
        return _log(base + x @ self.slopes, starts, group)

    @classmethod
    def fit(cls, sizes, features, target, *, offset=None, penalty=10.0):
        """Fit one unit of observed or fractional target mass per choice set."""
        x, base, starts, group = _inputs(sizes, features, offset)
        y = np.asarray(target, dtype=float)
        if (
            y.shape != (len(x),)
            or not np.isfinite(y).all()
            or (y < 0).any()
            or not np.allclose(np.add.reduceat(y, starts), 1.0, rtol=0, atol=1e-10)
        ):
            raise ValueError("each group requires unit target mass")
        if isinstance(penalty, bool) or not np.isfinite(penalty) or penalty <= 0:
            raise ValueError("positive ridge penalty required")
        beta = np.zeros(x.shape[1])
        for _ in range(64):
            logp = _log(base + x @ beta, starts, group)
            p = np.exp(logp)
            grad = x.T @ (p - y) + penalty * beta
            # Center within group before forming the weighted covariance.
            centered = x - np.add.reduceat(x * p[:, None], starts, axis=0)[group]
            hessian = (centered.T * p) @ centered + penalty * np.eye(len(beta))
            step = np.linalg.solve(hessian, grad)
            size = grad @ step
            if not np.isfinite(size):
                raise ArithmeticError("nonfinite logit step")
            if size < 1e-12:
                return cls(tuple(beta))
            old = -(y @ logp) + 0.5 * penalty * (beta @ beta)
            for power in range(40):
                rate = 0.5**power
                b = beta - rate * step
                trial = _log(base + x @ b, starts, group)
                if -(y @ trial) + 0.5 * penalty * (b @ b) <= old - 1e-4 * rate * size + 1e-12 * max(
                    1, old
                ):
                    beta = b
                    break
            else:
                raise ArithmeticError("line search failed")
        raise ArithmeticError("conditional logit failed to converge")
