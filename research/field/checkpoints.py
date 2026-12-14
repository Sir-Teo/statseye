"""One game, one unit of influence across unevenly sampled forecast states."""

import numpy as np

from statseye.offset import OddsUpdate


def game_weights(group):
    """Give each game a total weight of one across its supplied checkpoints."""
    keys = np.asarray(group)
    if (
        keys.ndim != 1
        or keys.dtype.kind not in "iuUS"
        or (keys.dtype.kind in "US" and any(not k.strip() for k in keys))
    ):
        raise ValueError("expected integer or nonempty string game keys")
    _, index, counts = np.unique(keys, return_inverse=True, return_counts=True)
    return 1.0 / counts[index]


def fit_checkpoints(features, target, groups, *, prior=None, penalty=2.0, limit=30.0, initial=None):
    """Fit a shared logistic forecast for a terminal value in [0, 1].

    Pass only already released events, one row per selected snapshot.
    Binary targets, split settlements and soft targets are supported.
    The same group must always have the same target. Prior probabilities
    are offsets and are required again when calling the result's predict.
    With no offsets, use 0.5 for every prediction. Include a constant
    feature if an intercept is needed. Initial slopes accelerate refits
    without changing the objective.
    """
    x = np.asarray(features, float)
    y = np.asarray(target, float)
    weights = game_weights(groups)
    if x.ndim != 2 or not x.shape[1] or y.shape != (len(x),) or weights.shape != y.shape:
        raise ValueError("unaligned checkpoints")
    if not (
        np.isfinite(x).all()
        and ((0 <= y) & (y <= 1)).all()
        and np.isfinite(penalty)
        and penalty > 0
    ):
        raise ValueError("invalid observations or penalty")
    order = np.argsort(groups)
    same = np.asarray(groups)[order]
    if np.any((same[1:] == same[:-1]) & (np.diff(y[order]) != 0)):
        raise ValueError("different terminal values within one game")
    base = np.zeros_like(y)
    if prior is not None:
        p = np.asarray(prior, float)
        if p.shape != y.shape or not ((0 < p) & (p < 1)).all():
            raise ValueError("invalid offsets")
        base = np.log(p) - np.log1p(-p)
    n = x.shape[1]
    beta = np.zeros(n) if initial is None else np.array(initial, dtype=float, copy=True)
    if beta.shape != (n,) or not np.isfinite(beta).all():
        raise ValueError("invalid initial slopes")
    ridge = penalty * np.eye(n)

    def cost(b):
        z = base + x @ b
        return weights @ (np.logaddexp(0, z) - y * z) + 0.5 * penalty * (b @ b)

    for _ in range(64):
        z = base + x @ beta
        p = 1 / (1 + np.exp(-np.clip(z, -700, 700)))
        grad = x.T @ (weights * (p - y)) + penalty * beta
        hess = x.T @ ((weights * p * (1 - p))[:, None] * x) + ridge
        step = np.linalg.solve(hess, grad)
        gap = grad @ step
        if not np.isfinite(gap):
            raise ArithmeticError("unstable fit")
        if gap <= 1e-13:
            return OddsUpdate(tuple(beta), limit)
        rate = 1.0
        old = cost(beta)
        for _ in range(48):
            proposal = beta - rate * step
            if cost(proposal) <= old - 1e-4 * rate * gap + 1e-12 * max(1.0, old):
                beta = proposal
                break
            rate *= 0.5
        else:
            raise ArithmeticError("no decreasing step")
    raise ArithmeticError("unconverged checkpoint fit")
