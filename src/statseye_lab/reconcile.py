"""Couple two count forecasts using a reference law on valid outcomes."""

import numpy as np

from statseye.remainder import _mass


def _inputs(joint, successes):
    p = np.asarray(joint, float)
    b = _mass(successes)
    if (
        p.shape != (*b.shape, b.shape[1])
        or not np.isfinite(p).all()
        or (p < 0).any()
        or np.triu(p, 1).any()
    ):
        raise ValueError("expected aligned triangular probability tables")
    a = _mass(p.sum(axis=2))
    return p, a, b


def anchor_success(joint, successes):
    """Keep P(attempts | successes) and replace P(successes)."""
    p, _, b = _inputs(joint, successes)
    current = p.sum(1)
    if ((current == 0) & (b > 0)).any():
        raise ValueError("unsupported success count")
    return (
        np.divide(p, current[:, None, :], out=np.zeros_like(p), where=current[:, None, :] > 0)
        * b[:, None, :]
    )


def feasible_success(attempts, successes, *, reserve=0.001):
    """Cap each positive success tail by the corresponding available attempt mass."""
    a, b = map(_mass, (attempts, successes))
    if a.shape != b.shape or not np.isscalar(reserve) or not 0 <= reserve < 1:
        raise ValueError("expected matching supports and reserve in [0,1)")

    def tail(v):
        return v[:, :0:-1].cumsum(1)[:, ::-1]

    tails = np.minimum(tail(b), (1 - reserve) * tail(a))
    return -np.diff(
        np.column_stack((np.ones(len(a)), np.minimum(tails, 1), np.zeros(len(a)))), axis=1
    )


def _allocate(remaining, odds, target):
    """Solve sum_i mass_i * w*odds_i / (1+w*odds_i) = target for each batch row."""
    avail = remaining.sum(1)
    if (target > avail + 1e-11).any():
        raise ValueError("insufficient eligible attempts")
    full = target >= avail
    out = np.where(full[:, None], remaining, 0.0)
    active = np.flatnonzero((~full) & (target > 0))
    # Newton starts at the tangent bound from zero on a concave curve.
    # High-count tail odds can span many orders of magnitude.
    weight = np.zeros(len(target))
    for _ in range(128):
        if not len(active):
            return out
        m = remaining[active]
        q = odds[active]
        w = weight[active, None] * q
        inv = 1 / (1 + w)
        take = m * (w * inv)
        delta = target[active] - take.sum(1)
        done = abs(delta) <= 1e-12 * target[active]
        out[active[done]] = take[done]
        if done.all():
            return out
        slope = (m * q * inv * inv).sum(1)
        active = active[~done]
        if (slope[~done] <= 0).any():
            break
        weight[active] += delta[~done] / slope[~done]
    raise ArithmeticError("conditional odds did not converge")


def reconcile_counts(joint, successes, *, reserve=0.001, passes=8):
    """Preserve the attempt law and the feasible success law.

    Rows in the reference table are attempts, columns successes, both
    counting from zero. Require positive mass in each legal cell for
    positive attempt rows. Alternating rescaling initializes dependence.
    The final descending assignment enforces the marginals directly.
    Use batches to bound scratch space. No parameters are fitted here.
    """
    if type(passes) is not int or passes < 0:
        raise ValueError("expected nonnegative pass count")
    p, a, b = _inputs(joint, successes)
    if (np.tril((p == 0) & (a[:, :, None] > 0))).any():
        raise ValueError("incomplete conditional support")
    goal = feasible_success(a, b, reserve=reserve)
    work = p.copy()
    for _ in range(passes):
        # Zero target columns are skipped in the preparatory sweeps.
        # This preserves strictly positive reference odds until assignment.
        col = work.sum(1)
        work *= np.divide(goal, col, out=np.ones_like(col), where=(goal > 0) & (col > 0))[
            :, None, :
        ]
        row = work.sum(2)
        work *= np.divide(a, row, out=np.zeros_like(a), where=row > 0)[:, :, None]
    cumulative = work.cumsum(2)
    remaining = a.copy()
    result = np.zeros_like(p)
    for j in range(a.shape[1] - 1, 0, -1):
        denominator = cumulative[:, j:, j - 1]
        odds = np.divide(
            work[:, j:, j], denominator, out=np.zeros_like(denominator), where=denominator > 0
        )
        take = _allocate(remaining[:, j:], odds, goal[:, j])
        result[:, j:, j] = take
        remaining[:, j:] -= take
    result[:, :, 0] = remaining
    if not (result >= 0).all() or not np.allclose(result.sum(1), goal, rtol=0, atol=1e-10):
        raise ArithmeticError("failed to reconcile count distributions")
    return result
