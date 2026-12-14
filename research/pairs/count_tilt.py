"""Regularized power and location calibration for count distributions."""

from dataclasses import dataclass
from math import isfinite
from numbers import Real

import numpy as np

from statseye.calibration import _matrix


def _features(p):
    k = np.arange(p.shape[1])
    mu = p @ k
    scale = np.sqrt(np.maximum(1, p @ (k * k) - mu**2))
    z = ((k - mu[:, None]) / scale[:, None]).clip(-4, 4)
    logp = np.zeros_like(p)
    np.log(p, out=logp, where=p > 0)
    return logp, z


def _law(p, x, z, a, b):
    # All exponents stay positive. The largest mass in each row bounds the normalizer.
    v = (1 + a) * x + b * z
    v[p == 0] = -np.inf
    q = np.exp(v)
    q /= q.sum(1, keepdims=True)
    if q.min(initial=1) == 0:
        q[(q == 0) & (p > 0)] = np.nextafter(0.0, 1.0)
    return q


def _loss(q, i, y, x, z, w, penalty):
    mass = q[i, y]
    if (mass < np.finfo(float).tiny).any():
        # Evaluate the selected tail exactly in log space when it underflows.
        a, b = w
        v = (1 + a) * x + b * z
        v[q == 0] = -np.inf
        nll = (np.log(np.exp(v).sum(1)) - v[i, y]).sum()
    else:
        nll = -np.log(mass).sum()
    return nll + penalty * 0.5 * (w @ w)


def _optimize(p, x, z, y, penalty, location, initial):
    if not len(y):
        return CountTilt()
    i = np.arange(len(p))
    observed = np.array([x[i, y].sum(), z[i, y].sum()])
    limit = np.array([0.75, 1.0 if location else 0.0])
    w = np.clip(initial, -limit, limit)
    for _ in range(24):
        q = _law(p, x, z, *w)
        u = np.einsum("ij,ij->i", q, x)
        v = np.einsum("ij,ij->i", q, z)
        g = np.array([u.sum(), v.sum()]) - observed + penalty * w
        h00 = np.einsum("ij,ij,ij->", q, x, x) - u @ u + penalty
        h01 = np.einsum("ij,ij,ij->", q, x, z) - u @ v
        h11 = np.einsum("ij,ij,ij->", q, z, z) - v @ v + penalty
        h = np.array([[h00, h01], [h01, h11]])
        step = -np.linalg.solve(h, g)
        # If one coordinate hits a bound, minimize the quadratic on that edge.
        if (abs(w + step) > limit).any():
            candidates = []
            for j in (0, 1):
                k = 1 - j
                for value in (-limit[j], limit[j]):
                    d = np.empty(2)
                    d[j] = value - w[j]
                    d[k] = np.clip(
                        -(g[k] + h[k, j] * d[j]) / h[k, k], -limit[k] - w[k], limit[k] - w[k]
                    )
                    candidates.append(d)
            step = min(candidates, key=lambda d: g @ d + 0.5 * d @ h @ d)
        if max(abs(step)) < 1e-9:
            break
        before = _loss(q, i, y, x, z, w, penalty)
        for _ in range(24):
            trial = np.clip(w + step, -limit, limit)
            q0 = _law(p, x, z, *trial)
            after = _loss(q0, i, y, x, z, trial, penalty)
            if after <= before + 1e-10 * max(before, 1):
                w = trial
                break
            step *= 0.5
        else:
            raise ArithmeticError("failed tilt line search")
    else:
        raise ArithmeticError("tilt did not converge")
    return CountTilt(*map(float, w))


@dataclass(frozen=True, slots=True)
class CountTilt:
    """Reweight count k by p(k)**power times exp(location * standardized k)."""

    power: float = 0.0
    location: float = 0.0

    def __post_init__(self):
        for value, bound in ((self.power, 0.75), (self.location, 1.0)):
            if isinstance(value, bool) or not isinstance(value, Real) or not abs(value) <= bound:
                raise ValueError("invalid count tilt")

    def apply(self, probabilities):
        p = _matrix(probabilities)
        if self.power == self.location == 0:
            return p.copy()
        return _law(p, *_features(p), self.power, self.location)

    @classmethod
    def fit(cls, probabilities, actual, *, penalty=100.0, location=True, initial=None):
        """Fit on released rows only. The penalty multiplies half the squared norm."""
        p = _matrix(probabilities)
        y = np.asarray(actual)
        if (
            y.shape != (len(p),)
            or y.dtype.kind not in "iu"
            or not ((0 <= y) & (y < p.shape[1])).all()
            or (p[np.arange(len(p)), y] == 0).any()
        ):
            raise ValueError("invalid or unsupported count")
        if (
            isinstance(penalty, bool)
            or not isinstance(penalty, Real)
            or not isfinite(penalty)
            or penalty <= 0
            or type(location) is not bool
        ):
            raise ValueError("invalid fit setting")
        if initial is None:
            initial = cls()
        if not isinstance(initial, cls):
            raise ValueError("invalid starting point")
        return _optimize(p, *_features(p), y, penalty, location, [initial.power, initial.location])
