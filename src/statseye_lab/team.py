"""Allocate externally drawn scores and capped playing time on CPU (fit extra)."""

from dataclasses import dataclass

import numpy as np

from statseye.sums import SumBridge, include_absence, split_absence


@dataclass(frozen=True)
class Contributions:
    """Rows align with the supplied team totals. Columns follow the input roster."""

    counts: np.ndarray
    active: np.ndarray
    unlisted: np.ndarray


class TeamAllocation:
    """Each listed participant either stays out or contributes a nonnegative count.

    Unlisted contributors have their own distribution for the aggregate.
    Absence and active zeros remain distinguishable. Contributor priors
    are independent before conditioning on the team total.
    """

    def __init__(self, participation, conditional, unlisted, *, limit=None):
        q = np.asarray(participation, dtype=float)
        conditional = tuple(np.array(x, dtype=float, copy=True) for x in conditional)
        if q.shape != (len(conditional),) or not len(q):
            raise ValueError("one appearance probability per participant required")
        parts = [include_absence(chance, p) for chance, p in zip(q, conditional, strict=True)]
        self._bridge = SumBridge([*parts, unlisted], limit=limit)
        self._q = q.copy()
        self._conditional = conditional
        self._active_zero = np.array(
            [
                chance * p[0] / x[0] / p.sum() if x[0] > 0 else 0.0
                for chance, p, x in zip(q, conditional, parts, strict=True)
            ]
        )

    @property
    def prior(self):
        return self._bridge.prior

    def revise(self, total):
        """Return posterior appearance chances, conditional PMFs and unlisted mass."""
        *parts, unlisted = self._bridge.marginals(total)
        revised = [
            split_absence(x, q, p)
            for x, q, p in zip(parts, self._q, self._conditional, strict=True)
        ]
        return np.array([v[0] for v in revised]), tuple(v[1] for v in revised), unlisted

    def sample(self, totals, *, rng):
        x = self._bridge.sample(totals, rng=rng)
        counts = x[:, :-1]
        active = (counts > 0) | (rng.random(counts.shape) < self._active_zero)
        return Contributions(counts, active, x[:, -1])


def playing_time(active, weights, durations, slots, *, unlisted=None, minimum=1 / 60):
    """Redistribute workload on each draw, respecting active flags and duration.

    Positive weights are relative playing-time preferences. Each active
    participant gets at least minimum time. Return listed time and the total
    time assigned to unlisted participants. Reserve one unlisted participant
    when requested, and enough to fill all slots for short rosters.
    """
    a = np.asarray(active)
    if a.ndim != 2 or a.dtype != np.bool_ or type(slots) is not int or slots <= 0:
        raise ValueError("expected an active mask and positive integer slots")
    n, m = a.shape
    w = np.broadcast_to(np.asarray(weights, float), a.shape)
    cap = np.broadcast_to(np.asarray(durations, float), (n,))
    unknown = np.zeros(n, bool) if unlisted is None else np.asarray(unlisted)
    if (
        unknown.dtype != np.bool_
        or unknown.shape != (n,)
        or not np.isfinite(w).all()
        or (w[a] <= 0).any()
        or not np.isfinite(cap).all()
        or not np.isfinite(minimum)
        or minimum <= 0
        or (cap < minimum).any()
    ):
        raise ValueError("invalid durations, weights or reserve flags")
    extras = np.maximum(unknown.astype(int), slots - a.sum(1))
    budget = slots * cap
    if ((a.sum(1) + extras) * minimum > budget).any():
        raise ValueError("minimum allocations exceed playing-time budget")
    # Give each reserve the average weight of one slot over the remaining budget.
    reserve = np.where(
        extras > 0,
        np.maximum(extras * minimum, extras * np.minimum(cap, cap * slots / (a.sum(1) + extras))),
        0.0,
    )
    reserve = np.minimum(reserve, budget - minimum * a.sum(1))
    out = a * minimum
    room = cap[:, None] - minimum
    free = a.copy()
    for _ in range(m + 1):
        denom = np.where(free, w, 0.0).sum(1)
        left = budget - reserve - out.sum(1)
        factor = np.divide(np.maximum(left, 0.0), denom, out=np.zeros(n), where=denom > 0)
        extra = np.where(free, w * factor[:, None], 0.0)
        hit = free & (extra > room)
        complete = ~hit.any(1)
        out += np.where(complete[:, None], extra, np.where(hit, room, 0.0))
        free &= ~hit & ~complete[:, None]
        if not free.any():
            break
    if not np.allclose(out.sum(1) + reserve, budget, atol=1e-9, rtol=0):
        raise ArithmeticError("playing time not conserved")
    return out, reserve
