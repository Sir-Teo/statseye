"""Time-uniform paired half-Brier comparisons with simultaneous issue blocks."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from heapq import heappop, heappush
from math import exp, fsum, isfinite, log, log1p, sqrt
from numbers import Real

from statseye.core import identifier, instant

FRACTIONS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 0.75, 0.95)


def _probability(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not 0 <= value <= 1:
        raise ValueError("invalid probability")
    return float(value)


def _vector(p):
    if isinstance(p, Real):
        x = _probability(p)
        return (1 - x, x)
    if not isinstance(p, (tuple, list)) or len(p) < 2:
        raise ValueError("expected a probability or a class vector")
    v = tuple(_probability(x) for x in p)
    if abs(fsum(v) - 1) > 1e-10:
        raise ValueError("class probabilities must sum to one")
    return v


def advantages(reference, candidate):
    """Reference loss minus candidate loss for each possible class."""
    a, b = map(_vector, (reference, candidate))
    if len(a) != len(b):
        raise ValueError("different class counts")
    offset = 0.5 * fsum((p - q) * (p + q) for p, q in zip(a, b, strict=True))
    return tuple((q - p) + offset for p, q in zip(a, b, strict=True))


@dataclass(frozen=True, slots=True)
class Evidence:
    blocks: int
    issued: int
    missing: int
    mean_gain: float
    lower: float
    upper: float
    log_e: float
    peak_log_e: float


class ScoreSequence:
    """Commit simultaneous questions before feedback. Give each block equal weight.

    Supply mappings keyed by unique question ID within an issue. The
    outcomes must contain every key. Use None for a predeclared missed
    observation (zero gain). Numeric values are binary probabilities,
    including fractional realizations. Multiclass outcomes use one-hot
    or fractional vectors in the same order as the forecasts.

    The normal-mixture interval covers the running mean of conditional
    expected improvements. Log evidence tests a different, stronger null
    of no conditional advantage in any block. Choose rho and alpha before
    starting. No overlapping blocks or retrospective corrections.
    """

    def __init__(self, *, rho, alpha=0.05):
        if (
            not all(
                isinstance(x, Real) and not isinstance(x, bool) and isfinite(x)
                for x in (rho, alpha)
            )
            or not 0 < alpha < 1
            or not 1e-300 <= rho <= 1e300
        ):
            raise ValueError("invalid mixture parameters")
        self._rho = float(rho)
        self._alpha = float(alpha)
        self._pending = None
        self._released = None
        self._n = self._rows = self._missing = 0
        self._sum = self._v = self._peak = 0.0
        self._log = (0.0,) * len(FRACTIONS)

    def issue(self, at: datetime, reference: Mapping, candidate: Mapping):
        t = instant(at)
        if self._pending is not None or (self._released is not None and t < self._released):
            raise ValueError("unresolved or overlapping block")
        if (
            not isinstance(reference, Mapping)
            or not isinstance(candidate, Mapping)
            or not reference
            or reference.keys() != candidate.keys()
        ):
            raise ValueError("unpaired questions")
        gains = {identifier(k): advantages(reference[k], candidate[k]) for k in reference}
        self._pending = t, gains

    def resolve(self, at: datetime, outcomes: Mapping) -> Evidence:
        t = instant(at)
        if self._pending is None or t <= self._pending[0]:
            raise ValueError("expected a prior issue")
        gains = self._pending[1]
        if not isinstance(outcomes, Mapping) or outcomes.keys() != gains.keys():
            raise ValueError("incomplete block")
        values = []
        for k, g in gains.items():
            if outcomes[k] is None:
                continue
            y = _vector(outcomes[k])
            if len(y) != len(g):
                raise ValueError("outcome class count")
            values.append(fsum(a * b for a, b in zip(y, g, strict=True)) / fsum(y))
        n = len(gains)
        lower = fsum(min(0.0, min(v)) for v in gains.values()) / n
        upper = fsum(max(0.0, max(v)) for v in gains.values()) / n
        gain = min(upper, max(lower, fsum(values) / n))
        self._sum += gain
        self._v += ((upper - lower) / 2) ** 2
        self._n += 1
        self._rows += n
        self._missing += n - len(values)
        self._pending = None
        self._released = t
        self._log = tuple(
            z + log1p(f * gain / max(-lower, 1e-12))
            for z, f in zip(self._log, FRACTIONS, strict=True)
        )
        top = max(self._log)
        evidence = top + log(fsum(exp(x - top) for x in self._log) / len(self._log))
        self._peak = max(self._peak, evidence)
        radius = sqrt((self._rho + self._v) * (log1p(self._v / self._rho) - 2 * log(self._alpha)))
        return Evidence(
            self._n,
            self._rows,
            self._missing,
            self._sum / self._n,
            max(-1.0, (self._sum - radius) / self._n),
            min(1.0, (self._sum + radius) / self._n),
            evidence,
            self._peak,
        )


@dataclass(frozen=True, slots=True)
class ConcurrentEvidence:
    blocks: int
    pending_blocks: int
    streams: int
    resolved_rows: int
    missing: int
    mean_gain: float
    lower: float
    upper: float


class ConcurrentScores:
    """Allocate simultaneous forecasts to the first free non-overlapping stream.

    Send all releases before the single issue at a given time. Resolve using
    the integer ticket returned at issue. The reported interval covers the
    block-weighted mean conditional advantage over resolved blocks only.
    """

    def __init__(self, *, rho, alpha=0.05):
        ScoreSequence(rho=rho, alpha=alpha)
        self._rho = float(rho)
        self._alpha = float(alpha)
        self._clock = self._issued_at = None
        self._next = 0
        self._active = {}
        self._streams = []
        self._free = []
        self._latest = {}

    def issue(self, at: datetime, reference: Mapping, candidate: Mapping) -> int:
        t = instant(at)
        if t == self._issued_at or (self._clock is not None and t < self._clock):
            raise ValueError("group simultaneous questions and issue in time order")
        if self._free:
            index = self._free[0]
            self._streams[index].issue(t, reference, candidate)
            heappop(self._free)
        else:
            index = len(self._streams)
            k = index + 1
            stream = ScoreSequence(rho=self._rho, alpha=self._alpha / (k * (k + 1)))
            stream.issue(t, reference, candidate)
            self._streams.append(stream)
        self._clock = self._issued_at = t
        self._next += 1
        self._active[self._next] = index
        return self._next

    def resolve(self, at: datetime, ticket: int, outcomes: Mapping) -> ConcurrentEvidence:
        t = instant(at)
        if type(ticket) is not int or ticket not in self._active:
            raise ValueError("invalid or already resolved ticket")
        if t < self._clock or t == self._issued_at:
            raise ValueError("release before issuing at that instant")
        index = self._active[ticket]
        self._latest[index] = self._streams[index].resolve(t, outcomes)
        self._clock = t
        del self._active[ticket]
        heappush(self._free, index)
        items = self._latest.values()
        count = sum(x.blocks for x in items)
        return ConcurrentEvidence(
            count,
            len(self._active),
            len(self._streams),
            sum(x.issued for x in items),
            sum(x.missing for x in items),
            fsum(x.blocks * x.mean_gain for x in items) / count,
            fsum(x.blocks * x.lower for x in items) / count,
            fsum(x.blocks * x.upper for x in items) / count,
        )
