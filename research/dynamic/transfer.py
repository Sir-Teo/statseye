"""Roll the selected annual calibration forward to extra price observations."""

import numpy as np

from research.arena.data import require
from research.frontier.counts import STATS5, context, threshold


def probability(d, means, season, index, stat, strikes):
    g = d["pg"]
    year = d["year"][g]
    t = d["cut"][g]
    y = d["py"]
    x = d["px"]
    start = t[year == season].min()
    fit = (year >= 2018) & (year < season) & (d["ready"][g] <= start) & (y[:, 0] > 0)
    require(np.all(year[index] == season) and np.all(t[fit] < start), "calibration boundary")
    out = np.full(len(index), np.nan)
    for j, k in enumerate(STATS5, 1):
        b = stat == k
        if not b.any():
            continue
        ix = index[b]
        pair = context(x[fit], k), context(x[ix], k)
        pmf = threshold(np.maximum(means[fit, j], 0), np.maximum(means[ix, j], 0), y[fit, j], pair)
        tail = pmf[:, ::-1].cumsum(1)[:, ::-1]
        out[b] = np.column_stack((tail, np.zeros(len(ix))))[
            np.arange(len(ix)), np.minimum(strikes[b], pmf.shape[1])
        ]
    require(np.isfinite(out).all() and (out >= 0).all() and (out <= 1 + 1e-9).all(), "bad strike")
    return np.clip(out, 0, 1)
