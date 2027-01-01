"""Recover a full count distribution from sparse threshold probabilities."""

import numpy as np

from statseye.remainder import _mass
from statseye_lab.survival import project_survival


def anchor_counts(prior, rows, strikes, tails, *, reserve=0.0):
    """Adjust P(X >= strike) and preserve conditional shapes between strikes.

    Supply a matrix of prior masses on 0..K and three aligned vectors for
    observed tails. Each (row, strike) must be unique. Inconsistent tails
    are projected onto nonincreasing sequences. A positive interval must
    have prior support. Optionally blend back a fixed fraction of the prior
    after projection. Rows with no observations are returned unchanged.
    """
    p = _mass(prior)
    n, size = p.shape
    r, k = np.asarray(rows), np.asarray(strikes)
    v = np.asarray(tails, dtype=float)
    if r.ndim != 1 or k.shape != r.shape or v.shape != r.shape:
        raise ValueError("expected aligned tail observations")
    if not np.isscalar(reserve) or not 0 <= reserve <= 1:
        raise ValueError("invalid reserve fraction")
    if not len(r):
        return p.copy()
    if (
        r.dtype.kind not in "iu"
        or k.dtype.kind not in "iu"
        or not ((r >= 0) & (r < n) & (k > 0) & (k < size) & (v >= 0) & (v <= 1)).all()
    ):
        raise ValueError("invalid row, strike or probability")
    r, k = r.astype(np.intp), k.astype(np.intp)
    order = np.lexsort((k, r))
    r, k, v = r[order], k[order], v[order]
    same = r[1:] == r[:-1]
    if (same & (k[1:] == k[:-1])).any():
        raise ValueError("duplicate threshold")
    for row in np.unique(r[1:][same & (v[1:] > v[:-1])]):
        a, b = r.searchsorted([row, row + 1])
        v[a:b] = project_survival(k[a:b], v[a:b])
    # Non-overlapping bins in flattened row-major order. Direct segment
    # sums retain small masses that would cancel when differencing CDFs.
    starts = np.zeros((n, size), bool)
    starts[:, 0] = True
    starts[r, k] = True
    start = np.flatnonzero(starts)
    levels = np.ones(len(start))
    levels[np.searchsorted(start, r * size + k)] = v
    # The tail just beyond each row is zero.
    ends = np.r_[levels[1:], 0.0]
    ends[np.r_[start[1:] % size == 0, True]] = 0
    target = levels - ends
    actual = np.add.reduceat(p.ravel(), start)
    if ((actual == 0) & (target > 0)).any():
        raise ValueError("interval has no prior support")
    group = starts.ravel().cumsum() - 1
    factor = np.divide(p.ravel(), actual[group], out=np.zeros(p.size), where=actual[group] > 0)
    result = (factor * target[group]).reshape(p.shape)
    result = reserve * p + (1 - reserve) * result
    untouched = np.bincount(r, minlength=n) == 0
    result[untouched] = p[untouched]
    return result
