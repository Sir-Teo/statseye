"""Bounded online features for a family of contracts on increasing thresholds."""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import fsum, isfinite

from .core import instant

MINUTE = timedelta(minutes=1)
OWN = ("mid", "width", "age", "change", "missing_change")
RELATED = (
    "interpolation_gap",
    "unbracketed",
    "left_distance",
    "right_distance",
    "higher_conflict",
    "lower_conflict",
    "other_change",
    "missing_other",
)
COLUMNS = OWN + RELATED + tuple(prefix + k for prefix in ("stale_", "wide_") for k in RELATED)


def finite(v):
    return type(v) in (float, int) and isfinite(v)


@dataclass(frozen=True, slots=True)
class Quote:
    """One two-sided observation, or an explicit loss of the quote."""

    level: float
    at: datetime
    bid: float | None
    ask: float | None

    def __post_init__(self):
        object.__setattr__(self, "at", instant(self.at))
        if not finite(self.level):
            raise ValueError("invalid threshold")
        if self.ask is None and self.bid is None:
            return
        if not finite(self.bid) or not finite(self.ask) or not 0 < self.bid <= self.ask < 1:
            raise ValueError("invalid two-sided price")

    @property
    def mid(self):
        return None if self.bid is None else (self.bid + self.ask) / 2


class Ladder:
    """Use one stream per event, participant, statistic and settlement rule.

    Feed quotes at actual availability times, in order. A missing price may
    persist for at most two minutes. Send a null pair for a one-sided market
    to cancel immediately. Forecast queries may not precede the last input.
    """

    def __init__(self):
        self._bars = {}
        self._through = None

    def observe(self, quote: Quote):
        if not isinstance(quote, Quote):
            raise ValueError("expected a quote")
        if self._through is not None and quote.at < self._through:
            raise ValueError("regressing availability")
        series = self._bars.get(quote.level, [])
        if series and series[-1].at == quote.at:
            raise ValueError("duplicate quote")
        if quote.at != self._through:
            expiry = quote.at - 3 * MINUTE
            self._bars = {
                k: rows for k, v in self._bars.items() if (rows := [r for r in v if r.at >= expiry])
            }
        self._bars.setdefault(quote.level, []).append(quote)
        self._through = quote.at

    def features(self, cutoff):
        at = instant(cutoff)
        if self._through is not None and at < self._through:
            raise ValueError("future input")
        current = {}
        changes = {}
        for level, rows in self._bars.items():
            q = rows[-1]
            if q.mid is None or at - q.at > 2 * MINUTE:
                continue
            current[level] = q
            i = bisect_right(rows, at - MINUTE, key=lambda v: v.at)
            if i and rows[i - 1].mid is not None and at - rows[i - 1].at <= 3 * MINUTE:
                changes[level] = q.mid - rows[i - 1].mid
        keys = sorted(current)
        floor = {}
        low = 0.0
        for k in reversed(keys):
            low = max(low, current[k].mid)
            floor[k] = low
        total = fsum(changes.values())
        out = {}
        high = 1.0
        for i, k in enumerate(keys):
            q = current[k]
            p = q.mid
            high = min(high, p)
            left = keys[i - 1] if i else None
            right = keys[i + 1] if i + 1 < len(keys) else None
            dl = k - left if left is not None else 0.0
            dr = right - k if right is not None else 0.0
            gap = 0.0
            if dl and dr:
                gap = (dr * current[left].mid + dl * current[right].mid) / (dl + dr) - p
            age = (at - q.at) / MINUTE
            width = q.ask - q.bid
            delta = changes.get(k, 0.0)
            n = len(changes) - int(k in changes)
            own = (p, width, age, delta, float(k not in changes))
            other = (
                gap,
                float(not (dl and dr)),
                dl,
                dr,
                floor[k] - p,
                high - p,
                (total - delta) / max(1, n),
                float(not n),
            )
            out[k] = (
                own
                + other
                + tuple(v * flag for flag in (age > 0, width > 0.01000001) for v in other)
            )
        return out


@dataclass(frozen=True, slots=True)
class PriceChange:
    """Frozen five-minute midpoint change, applicable only after its training boundary."""

    through: datetime
    bias: float
    weights: tuple[float, ...]

    def __post_init__(self):
        object.__setattr__(self, "through", instant(self.through))
        if (
            not isinstance(self.weights, tuple)
            or len(self.weights) != len(COLUMNS)
            or not all(finite(v) for v in (self.bias, *self.weights))
        ):
            raise ValueError("invalid coefficients")

    def predict(self, ladder: Ladder, cutoff):
        if instant(cutoff) < self.through:
            raise ValueError("model trained after cutoff")
        out = {}
        for k, x in ladder.features(cutoff).items():
            delta = self.bias + fsum(a * b for a, b in zip(self.weights, x, strict=True))
            out[k] = min(1.0, max(0.0, x[0] + max(-0.05, min(0.05, delta))))
        return out
