"""Leave-one-out roster features for scenario forecasts (fit extra)."""

import numpy as np


def peer_totals(group, contribution):
    """Sum the other rows in each group, keeping the original row order.

    Pass one integer or string group key per row (e.g. match and side
    encoded together), and a vector or matrix of additive contributions.
    The caller must supply one row per participant per group. Two local
    scans keep the target value out of its own sum even in floating point.
    """
    keys = np.asarray(group)
    x = np.asarray(contribution, dtype=float)
    if (
        keys.ndim != 1
        or keys.dtype.kind not in "iuUS"
        or not keys.size
        or x.ndim not in (1, 2)
        or len(x) != len(keys)
        or not x.size
        or not np.isfinite(x).all()
    ):
        raise ValueError("expected aligned group keys and finite contributions")
    order = np.argsort(keys, kind="stable")
    ids = keys[order]
    starts = np.flatnonzero(ids[1:] != ids[:-1]) + 1
    out = np.zeros_like(x)
    with np.errstate(over="ignore", invalid="ignore"):
        for rows in np.split(order, starts):
            if len(rows) > 1:
                values = x[rows]
                out[rows[1:]] = np.cumsum(values[:-1], axis=0)
                out[rows[:-1]] += np.cumsum(values[:0:-1], axis=0)[::-1]
    if not np.isfinite(out).all():
        raise ValueError("peer sum overflow")
    return out
