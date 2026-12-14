"""Reconcile noisy probabilities of overlapping events on a finite support (fit extra)."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class EvidenceFit:
    """Revised scenario masses, implied event probabilities and solver diagnostics."""

    mass: np.ndarray
    probabilities: np.ndarray
    iterations: int
    residual: float


def _partition(flags, prior):
    # Collapse columns sharing every event outcome. Their odds cannot change
    # relative to one another in a minimum-relative-entropy update.
    packed = np.ascontiguousarray(np.packbits(flags.T, axis=1))
    keys = packed.view(np.dtype((np.void, packed.shape[1]))).ravel()
    _, first, ids = np.unique(keys, return_index=True, return_inverse=True)
    return flags[:, first].astype(float), np.bincount(ids, weights=prior), ids


def reconcile_events(prior, events, probabilities, variance, *, tolerance=1e-10, max_iter=60):
    """Adjust an arbitrary discrete law toward overlapping event estimates.

    events is Boolean with shape (number of estimates, *prior.shape).
    A NaN estimate is skipped. A larger positive penalty variance gives
    less weight to matching its estimate. The fit minimizes KL(new || prior)
    plus half the sum of squared discrepancies divided by variance.
    """
    p = np.asarray(prior, float)
    a = np.asarray(events)
    q = np.asarray(probabilities, float)
    if (
        p.ndim < 1
        or not np.isfinite(p).all()
        or (p < 0).any()
        or abs(p.sum() - 1) > 1e-10
        or q.ndim != 1
        or a.dtype != np.bool_
        or a.shape != (len(q), *p.shape)
        or ((q < 0) | (q > 1)).any()
    ):
        raise ValueError("invalid scenario masses, event masks or probabilities")
    if type(max_iter) is not int or max_iter < 1 or not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("invalid iteration limit or tolerance")
    v = np.broadcast_to(np.asarray(variance, float), q.shape)
    use = ~np.isnan(q)
    v = v[use]
    if not np.isfinite(v).all() or (v <= 0).any():
        raise ValueError("expected positive finite penalty variances")
    p = p / p.sum()
    flags = a.reshape(len(q), p.size)
    if not use.any():
        return EvidenceFit(p, flags @ p.ravel(), 0, 0.0)
    active = p.ravel() > 0
    base = p.ravel()[active]
    x, weight, index = _partition(flags[use][:, active], base)
    q = q[use]
    logw = np.log(weight)
    z = np.zeros(len(q))

    def evaluate(b):
        logmass = logw + b @ x
        high = logmass.max()
        mass = np.exp(logmass - high)
        norm = mass.sum()
        cost = high + np.log(norm) + b @ (0.5 * v * b - q)
        return cost, mass / norm

    # Dual gradient is predicted minus observed probability plus v*z.
    # Its Hessian is the event covariance plus a positive diagonal.
    for i in range(max_iter + 1):
        cost, mass = evaluate(z)
        mean = x @ mass
        grad = mean - q + v * z
        residual = float(np.max(abs(grad)))
        if residual <= tolerance:
            out = np.zeros(p.size)
            out[active] = mass[index] * (base / weight[index])
            return EvidenceFit(out.reshape(p.shape), flags @ out, i, residual)
        if i == max_iter:
            break
        centered = x - mean[:, None]
        hessian = (centered * mass) @ centered.T
        hessian.flat[:: len(q) + 1] += v
        step = np.linalg.solve(hessian, grad)
        decrease = grad @ step
        size = 1.0
        for _ in range(40):
            next_z = z - size * step
            next_cost, _ = evaluate(next_z)
            if next_cost <= cost - 1e-4 * size * decrease + 1e-14:
                z = next_z
                break
            size *= 0.5
        else:
            raise ArithmeticError("failed to find a descent step")
    raise ArithmeticError("event probabilities did not converge")


def match_partitions(prior, partitions, *, tolerance=1e-10, max_iter=500):
    """Match exact categorical probabilities by iterative proportional fitting.

    Each partition is a pair (labels, probabilities). Labels are zero-based
    integer category indices of the same shape as prior. Constraints must
    be jointly feasible on the prior support. The output minimizes relative
    entropy there and never introduces mass in previously impossible cells.
    """
    mass = np.array(prior, dtype=float, copy=True)
    if (
        mass.ndim < 1
        or not np.isfinite(mass).all()
        or (mass < 0).any()
        or abs(mass.sum() - 1) > 1e-10
    ):
        raise ValueError("invalid scenario masses")
    if type(max_iter) is not int or max_iter < 1 or not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("invalid iteration limit or tolerance")
    mass /= mass.sum()
    rules = []
    for labels, target in partitions:
        index = np.asarray(labels)
        q = np.asarray(target, dtype=float)
        if (
            q.ndim != 1
            or not np.isfinite(q).all()
            or (q < 0).any()
            or abs(q.sum() - 1) > 1e-10
            or index.shape != mass.shape
            or not np.issubdtype(index.dtype, np.integer)
            or (index < 0).any()
            or (index >= len(q)).any()
        ):
            raise ValueError("invalid categorical partition")
        rules.append((index.astype(np.intp, copy=False).ravel(), q / q.sum()))
    flat = mass.ravel()
    for _ in range(max_iter):
        for ix, q in rules:
            current = np.bincount(ix, weights=flat, minlength=len(q))
            if ((q > 0) & (current == 0)).any():
                raise ValueError("target category has no support")
            # Normalize first to avoid overflowing the ratio for tiny cells.
            np.divide(flat, current[ix], out=flat, where=current[ix] > 0)
            flat *= q[ix]
        if all(
            np.max(abs(np.bincount(ix, weights=flat, minlength=len(q)) - q)) <= tolerance
            for ix, q in rules
        ):
            return flat.reshape(mass.shape)
    raise ArithmeticError("categorical constraints did not converge")
