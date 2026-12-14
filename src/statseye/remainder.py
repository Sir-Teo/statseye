"""Discrete forecasts for a partly observed count, including signed corrections."""

from math import lgamma

import numpy as np


def _observed(x, n, size):
    a = np.asarray(x)
    if a.shape != (n,) or a.dtype.kind not in "iu" or not ((a >= 0) & (a < size)).all():
        raise ValueError("expected in-range integer counts")
    return a.astype(np.int64, copy=False)


def _mass(x):
    v = np.asarray(x, dtype=float)
    if (
        v.ndim != 2
        or v.shape[1] < 2
        or not (v >= 0).all()
        or not np.allclose(v.sum(1), 1, atol=1e-9, rtol=0)
    ):
        raise ValueError("expected normalized count distributions")
    return v


def _shift(v, seen, origin, size):
    """Add current counts, folding overflow into the two boundary bins."""
    ix = seen[:, None] + np.arange(v.shape[1]) - origin
    ix = np.clip(ix, 0, size - 1) + np.arange(len(v))[:, None] * size
    return np.bincount(ix.ravel(), weights=v.ravel(), minlength=len(v) * size).reshape(len(v), size)


def partial_count(prior, observed, fraction, *, condition=False):
    """Update full-game count mass given a partial count and elapsed exposure.

    By default retain a random fraction (1 - fraction) of an independent
    prior draw as the remainder. With condition=True, reweight the original
    total by the binomial likelihood of observing the partial count. The
    latter requires positive prior mass on at least one possible total.
    Exposure may be a scalar or a vector, one per row.
    """
    p = _mass(prior)
    n, size = p.shape
    seen = _observed(observed, n, size)
    f = np.asarray(fraction, dtype=float)
    if f.ndim not in (0, 1) or (f.ndim == 1 and f.shape != (n,)) or not ((0 < f) & (f < 1)).all():
        raise ValueError("elapsed exposure must lie strictly inside (0,1)")
    index = np.arange(size)
    factorial = np.array([lgamma(i + 1) for i in range(size)])
    if condition:
        # Terms depending on the observation alone cancel when normalizing.
        diff = index[None, :] - seen[:, None]
        log = np.full_like(p, -np.inf)
        np.log(p, out=log, where=p > 0)
        log += factorial[index] - factorial[diff.clip(0)] + diff * np.log1p(-f).reshape(-1, 1)
        log[diff < 0] = -np.inf
        top = log.max(1, keepdims=True)
        if not np.isfinite(top).all():
            raise ValueError("impossible observed count under prior")
        mass = np.exp(log - top)
        return mass / mass.sum(1, keepdims=True)
    if f.ndim == 0:
        diff = index[:, None] - index
        log = (
            factorial[:, None]
            - factorial
            - factorial[diff.clip(0)]
            + index * np.log1p(-f)
            + diff * np.log(f)
        )
        log[diff < 0] = -np.inf
        mass = p @ np.exp(log)
    else:
        # O(rows * support) memory even with row-specific exposure.
        mass = np.zeros_like(p)
        current = np.ones((n, 1))
        for total in range(size):
            mass[:, : total + 1] += p[:, total, None] * current
            if total + 1 < size:
                nxt = np.zeros((n, total + 2))
                nxt[:, 1:] = (1 - f[:, None]) * current
                nxt[:, :-1] += f[:, None] * current
                current = nxt
    return _shift(mass, seen, 0, size)


class Remainder:
    """Streaming empirical distributions in fixed partitions of game states.

    Each column of the integer assignments is an independent partition,
    e.g. a tree's leaf ID. Keys need not be contiguous. Update exactly once
    per released example. Keep the partition definition fixed thereafter.
    Predictions average the available empirical laws across partitions,
    ignoring empty cells. A row with no history requires a fallback law.
    """

    def __init__(self, size):
        if type(size) is not int or size < 2:
            raise ValueError("expected count support size >= 2")
        self.size = size
        self._tables = []

    def _keys(self, x):
        a = np.asarray(x)
        if a.ndim != 2 or not a.shape[1] or a.dtype.kind not in "iu":
            raise ValueError("expected a matrix of integer cell IDs")
        if self._tables and a.shape[1] != len(self._tables):
            raise ValueError("changed partition count")
        return a

    def update(self, assignments, observed, final):
        a = self._keys(assignments)
        seen = _observed(observed, len(a), self.size)
        actual = _observed(final, len(a), self.size)
        y = actual - seen + self.size - 1
        width = 2 * self.size - 1
        if not self._tables:
            self._tables = [{} for _ in a.T]
        for ids, table in zip(a.T, self._tables, strict=True):
            keys, codes = np.unique(ids, return_inverse=True)
            hist = np.bincount(codes * width + y, minlength=len(keys) * width).reshape(
                len(keys), width
            )
            for key, row in zip(keys, hist, strict=True):
                if key in table:
                    table[key] += row
                else:
                    table[key] = row.copy()

    def predict(self, assignments, observed, *, fallback=None):
        a = self._keys(assignments)
        seen = _observed(observed, len(a), self.size)
        hist = np.zeros((len(a), 2 * self.size - 1))
        if self._tables:
            for ids, table in zip(a.T, self._tables, strict=True):
                keys, codes = np.unique(ids, return_inverse=True)
                mass = np.zeros((len(keys), hist.shape[1]))
                for i, key in enumerate(keys):
                    if key in table:
                        row = table[key]
                        mass[i] = row / row.sum()
                hist += mass[codes]
        count = hist.sum(1, keepdims=True)
        out = _shift(hist / np.maximum(count, 1), seen, self.size - 1, self.size)
        missing = count[:, 0] == 0
        if fallback is not None:
            alt = _mass(fallback)
            if alt.shape != out.shape:
                raise ValueError("unaligned fallback")
            out[missing] = alt[missing]
        elif missing.any():
            raise ValueError("no released history for this state")
        return out


def replay_remainder(
    assignments, observed, final, *, size, decision, released, evaluate, fallback=None
):
    """Replay fixed partitions with label availability measured on one integer clock.

    Rows can arrive in any order. A label enters once at the first decision
    on or after its release. Use the same decision time for a frozen batch.
    Return predictions in original evaluated row order. The optional fallback
    has one row per evaluation, in that same order.
    """
    law = Remainder(size)
    cells = law._keys(assignments)
    n = len(cells)
    seen = _observed(observed, n, size)
    actual = _observed(final, n, size)
    at, ready, use = map(np.asarray, (decision, released, evaluate))
    if any(a.shape != (n,) or a.dtype.kind != "i" for a in (at, ready)) or (ready <= at).any():
        raise ValueError("expected signed integer clocks and release strictly after decision")
    if use.dtype.kind != "b" or use.shape != (n,):
        raise ValueError("expected boolean evaluation mask")
    result = np.empty((int(use.sum()), size))
    if fallback is not None:
        fallback = _mass(fallback)
        if fallback.shape != result.shape:
            raise ValueError("unaligned replay fallback")
    pending = np.argsort(ready, kind="stable")
    stamps = ready[pending]
    rows = np.flatnonzero(use)
    order = np.argsort(at[rows], kind="stable")
    times, starts = np.unique(at[rows[order]], return_index=True)
    cursor = 0
    for i, t in enumerate(times):
        stop = np.searchsorted(stamps, t, side="right")
        if stop > cursor:
            add = pending[cursor:stop]
            law.update(cells[add], seen[add], actual[add])
            cursor = stop
        j = order[starts[i] : starts[i + 1] if i + 1 < len(starts) else None]
        target = rows[j]
        result[j] = law.predict(
            cells[target], seen[target], fallback=None if fallback is None else fallback[j]
        )
    return result
