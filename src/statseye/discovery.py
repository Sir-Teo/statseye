"""How far did complementary prices travel beyond their two spreads?"""

from dataclasses import dataclass

import numpy as np

from .attribution import score_terms
from .execution import PaperCosts


@dataclass(frozen=True, slots=True)
class QuoteChange:
    """Signed midpoint, non-overlap and net non-overlap at a later checkpoint."""

    observed: np.ndarray
    midpoint: np.ndarray
    spread: np.ndarray
    net: np.ndarray


def _pairs(v):
    p = np.asarray(v, float)
    if p.ndim != 2 or p.shape[1] != 2:
        raise ValueError("expected two asks per row")
    if not ((p > 0) & (p < 1)).all() or (p.sum(1) < 1 - 1e-12).any():
        raise ValueError("invalid or crossed offer")
    return p


DEFAULT_COSTS = PaperCosts()


def quote_change(initial, later, *, costs=DEFAULT_COSTS):
    """Compare aligned YES and NO asks. Use NaN pairs for unavailable endpoints.

    Positive is toward YES, negative toward NO. Missing changes count as
    zero for measuring observable movement. Keep observed for conditional
    scores. Non-overlap is a hindsight measure assuming perfect access.
    Check timestamps, instrument identity and size separately.
    """
    if not isinstance(costs, PaperCosts):
        raise TypeError("expected PaperCosts")
    start = _pairs(initial)
    end = np.asarray(later, float)
    if end.shape != start.shape:
        raise ValueError("unaligned offers")
    seen = ~np.isnan(end).all(1)
    _pairs(end[seen])
    end = np.where(seen[:, None], end, start)

    def debit(x):
        return np.ceil((x + costs.rate * x * (1 - x)) * costs.ticks - 1e-9) / costs.ticks

    def difference(x, y):
        margin = np.maximum(1 - x - y[:, ::-1], 0)
        return margin[:, 0] - margin[:, 1]

    def clean(x):
        return np.where(abs(x) > 1e-12, x, 0.0)

    movement = ((end[:, 0] - start[:, 0]) - (end[:, 1] - start[:, 1])) / 2
    return QuoteChange(
        seen,
        clean(movement),
        clean(difference(start, end)),
        clean(difference(debit(start), debit(end))),
    )


@dataclass(frozen=True, slots=True)
class Revision:
    """Contributions to the Brier improvement of a frozen revision."""

    movement: np.ndarray
    remaining: np.ndarray
    penalty: np.ndarray

    @property
    def gain(self):
        return self.movement + self.remaining - self.penalty


def revision(reference, forecast, intermediate, actual):
    """Split alignment at an intermediate probability, keeping the original penalty."""
    total = score_terms(reference, forecast, actual)
    first = score_terms(reference, forecast, intermediate)
    return Revision(first.alignment, total.alignment - first.alignment, total.penalty)
