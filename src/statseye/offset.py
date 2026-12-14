"""Regularized binary updates to an existing probability forecast (fit extra)."""

from dataclasses import dataclass

import numpy as np


def _inputs(prior, features):
    p = np.asarray(prior, dtype=float)
    x = np.asarray(features, dtype=float)
    if x.ndim != 2 or not x.shape[1] or p.shape != (len(x),):
        raise ValueError("expected aligned probabilities and feature rows")
    if not (np.isfinite(x).all() and ((p > 0) & (p < 1)).all()):
        raise ValueError("expected finite features and probabilities strictly between zero and one")
    return p, x


def _sigmoid(z):
    return np.exp(-np.logaddexp(0.0, -z))


@dataclass(frozen=True, slots=True)
class OddsUpdate:
    """Apply a bounded change in log odds from a frozen ridge logistic fit."""

    slopes: tuple[float, ...]
    limit: float = 3.0

    def __post_init__(self):
        beta = np.asarray(self.slopes, dtype=float)
        if beta.ndim != 1 or not len(beta) or not np.isfinite(beta).all():
            raise ValueError("expected finite slopes")
        if not np.isfinite(self.limit) or self.limit <= 0:
            raise ValueError("expected positive limit")
        object.__setattr__(self, "slopes", tuple(beta.tolist()))

    def predict(self, prior, features):
        p, x = _inputs(prior, features)
        if x.shape[1] != len(self.slopes):
            raise ValueError("feature count differs from fit")
        shift = np.clip(x @ self.slopes, -self.limit, self.limit)
        result = _sigmoid(np.log(p) - np.log1p(-p) + shift)
        return np.where(shift == 0, p, result)

    @classmethod
    def fit(cls, prior, features, observed, *, penalty=10.0, limit=3.0):
        """Fit on released rows only. Include a constant feature for an intercept.

        Minimize summed binary log loss with the prior log odds as a fixed
        offset and half the penalty times squared slopes. Limit is only
        applied when predicting. An empty training set keeps the prior.
        """
        p, x = _inputs(prior, features)
        y = np.asarray(observed, dtype=float)
        if y.shape != p.shape or not ((y == 0) | (y == 1)).all():
            raise ValueError("expected aligned binary labels")
        if not np.isfinite(penalty) or penalty <= 0:
            raise ValueError("expected positive penalty")
        beta = np.zeros(x.shape[1])
        base = np.log(p) - np.log1p(-p)

        def loss(b):
            return np.logaddexp(0, (1 - 2 * y) * (base + x @ b)).sum() + 0.5 * penalty * (b @ b)

        for _ in range(64):
            prob = _sigmoid(base + x @ beta)
            grad = x.T @ (prob - y) + penalty * beta
            hessian = (x.T * (prob * (1 - prob))) @ x + penalty * np.eye(len(beta))
            step = np.linalg.solve(hessian, grad)
            size = grad @ step
            if not np.isfinite(size):
                raise ArithmeticError("nonfinite Newton step")
            if size <= 1e-14:
                return cls(tuple(beta), limit)
            old = loss(beta)
            rate = 1.0
            while loss(beta - rate * step) > old - 0.0001 * rate * size + 1e-12 * max(1.0, old):
                rate *= 0.5
                if rate < 1e-12:
                    raise ArithmeticError("line search failed")
            beta -= rate * step
        raise ArithmeticError("fit did not converge")
