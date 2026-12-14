"""Infer a small joint forecast from noisy pairwise binary probabilities."""

from math import fsum, isfinite, log

import numpy as np

from .events import BinarySpace, patterns


def _validated(probabilities, edges):
    p = np.asarray(probabilities, dtype=float)
    base = BinarySpace.forest(p)
    pairs = {}
    for i, j, both in edges:
        if (
            type(i) is not int
            or type(j) is not int
            or i == j
            or not 0 <= i < len(p)
            or not 0 <= j < len(p)
        ):
            raise ValueError("invalid pair indices")
        i, j = sorted((i, j))
        if (
            (i, j) in pairs
            or not isfinite(both)
            or not 0 <= both <= min(p[i], p[j])
            or fsum([1, -p[i], -p[j], both]) < -1e-14
        ):
            raise ValueError("duplicate or inconsistent pair")
        pairs[i, j] = float(both)
    return p, base, [(i, j, both) for (i, j), both in sorted(pairs.items())]


def information_forest(probabilities, edges):
    """Choose the highest mutual-information acyclic subset of candidate edges."""
    p, _, pairs = _validated(probabilities, edges)

    def weight(edge):
        i, j, both = edge
        a, b = p[i], p[j]
        cells = [
            (both, a, b),
            (a - both, a, 1 - b),
            (b - both, 1 - a, b),
            (fsum([1, -a, -b, both]), 1 - a, 1 - b),
        ]
        return fsum(q * (log(q) - log(u) - log(v)) for q, u, v in cells if q > 0)

    labels = list(range(len(p)))
    kept = []
    for edge in sorted(pairs, key=weight, reverse=True):
        i, j, _ = edge
        if labels[i] != labels[j]:
            labels = [labels[i] if m == labels[j] else m for m in labels]
            kept.append(edge)
    return BinarySpace.forest(p, kept), tuple(kept)


def pairwise_space(probabilities, edges, *, support=None, single_penalty=0.001, pair_penalty=0.01):
    """Soft moment fit on a legal product prior. Pair targets are P(i and j)."""
    if not all(isfinite(v) and v > 0 for v in (single_penalty, pair_penalty)):
        raise ValueError("positive finite penalties required")
    p, base, pairs = _validated(probabilities, edges)
    if support is not None:
        base = base.restrict(support)
    ok = base.mass > 0
    residual = patterns(base.n)[ok] - p
    columns = [residual]
    target = [0.0] * len(p)
    for i, j, both in pairs:
        columns.append((residual[:, i] * residual[:, j])[:, None])
        target.append(both - p[i] * p[j])
    x = np.column_stack(columns) - np.array(target)
    prior = np.log(base.mass[ok])
    penalty = np.array([single_penalty] * len(p) + [pair_penalty] * len(pairs))
    beta = np.zeros_like(penalty)

    def objective(b):
        values = prior + x @ b
        peak = values.max()
        e = np.exp(values - peak)
        z = e.sum()
        return peak + np.log(z) + 0.5 * ((penalty * b) @ b), e / z

    for _ in range(100):
        current, q = objective(beta)
        mean = q @ x
        gradient = mean + penalty * beta
        if np.max(np.abs(gradient)) < 1e-9:
            result = np.zeros_like(base.mass)
            result[ok] = q
            return BinarySpace(result)
        centered = x - mean
        hessian = centered.T @ (q[:, None] * centered) + np.diag(penalty)
        direction = np.linalg.solve(hessian, gradient)
        step = 1.0
        for _ in range(45):
            new = beta - step * direction
            if objective(new)[0] <= current - 1e-4 * step * (gradient @ direction) + 1e-14:
                beta = new
                break
            step *= 0.5
        else:
            raise ArithmeticError("failed pairwise line search")
    raise ArithmeticError("pairwise fit did not converge")


def intersection_bounds(intervals, *, independent=False):
    """Bounds on P(all true) from oriented marginal probability intervals."""
    data = np.asarray(intervals, dtype=float)
    if data.ndim != 2 or data.shape[1] != 2 or len(data) == 0 or not np.isfinite(data).all():
        raise ValueError("expected finite probability intervals")
    lo, hi = data.T
    if (lo < 0).any() or (hi > 1).any() or (lo > hi).any():
        raise ValueError("invalid probability interval")
    if independent:
        return float(lo.prod()), float(hi.prod())
    return max(0.0, fsum([*lo, 1 - len(data)])), float(hi.min())
