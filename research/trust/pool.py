"""Time-ordered convex pooling. Class labels have no role in the fitted weights."""

import numpy as np

from research.arena.data import require
from research.walkforward.clock import blocks


def validate(p, optional=False):
    require(p.ndim == 2, "invalid classes")
    ok = np.isfinite(p).all(axis=1)
    require(
        p.shape[1] >= 2
        and (ok.all() or (optional and np.isnan(p[~ok]).all()))
        and ((p[ok] >= 0) & (p[ok] <= 1)).all()
        and np.allclose(p[ok].sum(1), 1, rtol=0, atol=1e-9),
        "invalid classes",
    )
    return ok


def histories(keys, cut, ready, errors):
    """Same-time decisions receive identical state. Ignore never-released rows."""
    require(
        len(keys) == len(cut) == len(errors) and all(k and len(set(k)) == len(k) for k in keys),
        "participant identity",
    )
    require(np.isfinite(errors[np.isfinite(ready)]).all(), "invalid history")
    state = {}
    blank = np.zeros(errors.shape[1] + 1)
    out = np.empty((len(cut), len(blank)))
    updates = np.column_stack((np.ones(len(cut)), errors))
    for _, ix, added in blocks(cut, ready):
        for i in added:
            for k in keys[i]:
                state[k] = 0.8 * state.get(k, blank) + updates[i]
        for i in ix:
            total = blank
            for k in keys[i]:
                total = total + state.get(k, blank)
            out[i] = total / (5 * len(keys[i]) + total[0])
    return out


def inputs(d, delay=0):
    q, p, y = d["market"], d["sports"], d["target"]
    require(
        q.shape == p.shape == y.shape and len(q) == len(d["cut"]) and delay >= 0,
        "misaligned inputs",
    )
    validate(q)
    validate(p)
    observed = validate(y, True)
    ready = np.where(observed, d["ready"] + delay, np.inf)
    require(np.all(d["cut"] < d["ready"]) and np.isfinite(d["ready"]).all(), "invalid result clock")
    advantage = 0.5 * (((q - y) ** 2).sum(1) - ((p - y) ** 2).sum(1))
    h = histories(d["keys"], d["cut"], ready, advantage[:, None])
    gap = np.sqrt(((p - q) ** 2).sum(1) * 0.5)
    cols = [
        np.ones(len(q)),
        4 * gap,
        2 * (q * q).sum(1) - 1,
        2 * (p * p).sum(1) - 1,
        h[:, 0] * 2,
        20 * h[:, 1],
    ]
    if "width" in d:
        cols.extend([np.minimum(d["width"] * 20, 2), np.minimum(d["age"] / 120, 2)])
    return np.column_stack(cols), ready


def regression(cut, ready, x, information, signal, penalty):
    """Update from released sufficient statistics for a scalar coefficient times a vector."""
    require(
        x.shape[0] == len(cut) == len(information) == len(signal)
        and np.isfinite(x).all()
        and np.all(np.asarray(penalty) > 0)
        and np.all(information >= 0)
        and np.isfinite(information).all()
        and np.isfinite(signal[np.isfinite(ready)]).all(),
        "invalid regression",
    )
    gram = np.diag(np.broadcast_to(penalty, x.shape[1])).astype(float)
    rhs = np.zeros(x.shape[1])
    beta = rhs
    result = np.empty(len(x))
    for _, ix, added in blocks(cut, ready):
        if len(added):
            group = x[added]
            gram += group.T @ (information[added, None] * group)
            rhs += group.T @ signal[added]
            beta = np.linalg.solve(gram, rhs)
        result[ix] = x[ix] @ beta
    return result


def pool(d, ready, x, label="target"):
    q = d["market"]
    diff = d["sports"] - q
    target = d[label]
    valid = validate(target, True)
    clock = np.where(valid, ready, np.inf)
    info = 0.5 * (diff**2).sum(1)
    signal = 0.5 * (diff * (target - q)).sum(1)
    penalty = np.full(x.shape[1], 20.0)
    penalty[0] = 2
    w = np.clip(regression(d["cut"], clock, x, info, signal, penalty), 0, 1)
    return q + w[:, None] * diff, w
