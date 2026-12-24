"""Empirical joint scoring transitions for a fixed clock or segment (NumPy fit extra)."""

import numpy as np


def _integer(values):
    x = np.asarray(values)
    if (
        x.ndim != 1
        or x.dtype.kind not in "iuf"
        or not np.isfinite(x).all()
        or (np.abs(x.astype(float)) > 1e9).any()
        or not (x == np.floor(x)).all()
    ):
        raise ValueError("expected a vector of integer scores")
    return x.astype(np.int64)


class Finish:
    """Learn both sides' remaining points from earlier completed segments.

    The first side's lead is signed. With reflection, each game contributes
    half weight in each orientation. Maintain separate instances for each
    sport and clock. Release each observation once after it becomes known.
    """

    def __init__(self, limit, cap, *, prior=20.0, reflect=True):
        if (
            any(type(x) is not int or x < 1 for x in (limit, cap))
            or type(reflect) is not bool
            or not np.isfinite(prior)
            or prior <= 0
        ):
            raise ValueError("invalid scoring support or shrinkage")
        self.limit = limit
        self.cap = cap
        self.prior = float(prior)
        self.reflect = reflect
        self._counts = np.zeros((2 * cap + 1, limit + 1, limit + 1))
        self._ties = np.zeros(2 * cap + 1)

    def _index(self, lead):
        return np.clip(lead, -self.cap, self.cap) + self.cap

    def update(self, lead, first, second):
        m, a, b = map(_integer, (lead, first, second))
        if (
            m.shape != a.shape
            or m.shape != b.shape
            or (a < 0).any()
            or (b < 0).any()
            or (a > self.limit).any()
            or (b > self.limit).any()
        ):
            raise ValueError("mismatched or out-of-range scoring changes")
        w = 0.5 if self.reflect else 1.0
        for margin, h, v in ((m, a, b), (-m, b, a)) if self.reflect else ((m, a, b),):
            ix = self._index(margin)
            np.add.at(self._counts, (ix, h, v), w)
            np.add.at(self._ties, ix, w * (margin + h == v))

    def _law(self, lead, conditional):
        ix = self._index(lead)
        counts = self._counts.sum(0)
        if not counts.sum():
            raise ValueError("no released scores")
        # Half an observation across the full grid supplies tail support.
        base = (counts + 0.5 / counts.size) / (counts.sum() + 0.5)
        if not conditional:
            return np.broadcast_to(base, (len(ix), *base.shape))
        local = self._counts[ix]
        return (local + self.prior * base) / (local.sum((1, 2), keepdims=True) + self.prior)

    def joint(self, lead, *, conditional=True):
        """Batch of (first points added, second points added) tables."""
        return self._law(_integer(lead), conditional).copy()

    def distributions(self, lead, *, conditional=True):
        """Return change in lead, combined increments, and direct tie estimate.

        Change probabilities run from -limit through +limit. The total
        starts at zero. The direct tie estimate is a separate diagnostic
        for capped groups, not an extra constraint on the joint law.
        """
        lead = _integer(lead)
        ix = self._index(lead)
        keys, inv = np.unique(lead, return_inverse=True)
        mass = self._law(keys, conditional)
        a, b = np.indices(mass.shape[1:])

        def project(code):
            bins = 2 * self.limit + 1
            indices = code[None] + bins * np.arange(len(keys))[:, None, None]
            return np.bincount(
                indices.ravel(), weights=mass.ravel(), minlength=len(keys) * bins
            ).reshape(len(keys), bins)[inv]

        delta = project(a - b + self.limit)
        total = project(a + b)
        base = self._law([0], False)[0]
        background = np.bincount(
            (a - b + self.limit).ravel(), weights=base.ravel(), minlength=2 * self.limit + 1
        )
        tie = np.where(
            abs(lead) <= self.limit,
            background[self.limit - np.clip(lead, -self.limit, self.limit)],
            0.0,
        )
        direct = (self._ties[ix] + self.prior * tie) / (self._counts.sum((1, 2))[ix] + self.prior)
        return delta, total, direct


def tilted(table, first, second):
    """A joint table for sides who score ``first`` and ``second`` times as much as those it is from.

    Each average becomes that many times what it was, and the table is changed no more than
    that takes: cells are weighed by a power of what each side adds. Where points come one by
    one this is what faster scoring does. The little that unseen cells hold stays as it is, so
    it does not grow with the powers. A side is taken to score a third to three times as much.
    """
    table = np.asarray(table, dtype=float)
    ways = np.array([first, second], dtype=float)
    if not np.isfinite(ways).all() or (ways <= 0).any():
        raise ValueError("a side scores some positive number of times as much")
    ways = np.clip(ways, 1 / 3, 3)
    unseen = table.min()
    seen = (table - unseen).ravel()
    held = seen.sum()
    if held <= 0 or (ways == 1).all():
        return table.copy()
    seen = seen / held
    points = np.indices(table.shape).reshape(2, -1).astype(float)
    # Never past what the table can hold.
    goal = np.minimum((points @ seen) * ways, 0.95 * (np.array(table.shape) - 1))
    power = np.zeros(2)

    def law(power):
        up = power @ points
        w = seen * np.exp(up - up[seen > 0].max())
        return w / w.sum()

    def short(power):
        up = power @ points
        top = up[seen > 0].max()
        return np.log((seen * np.exp(up - top)).sum()) + top - power @ goal

    for _ in range(50):
        w = law(power)
        off = goal - points @ w
        if (np.abs(off) < 1e-10 * (1 + goal)).all():
            break
        apart = points - (points @ w)[:, None]
        step = np.linalg.solve((apart * w) @ apart.T + 1e-12 * np.eye(2), off)
        now, size = short(power), 1.0
        while short(power + size * step) > now and size > 1e-6:
            size /= 2
        power = power + size * step
    return (law(power) * held).reshape(table.shape) + unseen
