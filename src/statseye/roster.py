"""Reconcile playing and starting chances in competitions with fixed-size starting teams."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import exp, fsum, isfinite, log, log1p
from typing import Literal

_NEG = -float("inf")


@dataclass(frozen=True, slots=True)
class Role:
    """Three mutually exclusive outcomes. Bench means an appearance as a substitute."""

    start: float
    bench: float
    absent: float

    @property
    def play(self):
        return self.start + self.bench

    @property
    def start_if_playing(self):
        return self.start / self.play if self.play else 0.0


def _add(a, b):
    if a < b:
        a, b = b, a
    return a if b == _NEG else a + log1p(exp(b - a))


def _exact(prior, slots):
    """Marginalize over all teams with exactly slots starters in O(n × slots)."""
    logp = [(log(p) if p else _NEG, log1p(-p) if p < 1 else _NEG) for p in prior]
    initial = [0.0] + [_NEG] * slots

    def step(row, pair):
        yes, no = pair
        return [row[0] + no] + [_add(row[k] + no, row[k - 1] + yes) for k in range(1, slots + 1)]

    left = [initial]
    for pair in logp:
        left.append(step(left[-1], pair))
    if left[-1][slots] == _NEG:
        raise ValueError("infeasible roster")
    probs = [0.0] * len(prior)
    right = initial
    for i in reversed(range(len(prior))):
        included = _NEG
        for k in range(slots):
            included = _add(included, left[i][k] + right[slots - 1 - k])
        probs[i] = exp(min(0.0, logp[i][0] + included - left[-1][slots]))
        right = step(right, logp[i])
    return probs


def _sigmoid(z):
    v = exp(-abs(z))
    return 1 / (1 + v) if z >= 0 else v / (1 + v)


def _fixed(priors, slots):
    """Retain participation and tilt only the conditional starter odds."""
    forced = fsum(p for p, c in priors if c == 1)
    capacity = fsum(p for p, c in priors if c > 0)
    if forced > slots or capacity < slots:
        raise ValueError("infeasible roster with fixed participation")
    if forced == slots or capacity == slots:
        return [p if c == 1 or (capacity == slots and c > 0) else 0.0 for p, c in priors]
    logits = [log(c) - log1p(-c) if 0 < c < 1 else (_NEG if not c else -_NEG) for p, c in priors]
    lo, hi = -800.0, 800.0
    for _ in range(64):
        shift = (lo + hi) / 2
        starts = [p * _sigmoid(z + shift) for (p, _), z in zip(priors, logits, strict=True)]
        if fsum(starts) < slots:
            lo = shift
        else:
            hi = shift
    return starts


def roster(
    priors: Mapping[str, tuple[float, float]],
    slots: int,
    *,
    unlisted: float = 0.0,
    news: Mapping[str, Literal["starter", "out", "reserve"]] | None = None,
    preserve_play: bool = False,
) -> tuple[dict[str, Role], float]:
    """Return role probabilities and expected starter count outside the list.

    Inputs are (P(plays), P(starts | plays)). The default conditions independent
    three-state priors on the exact starter count. preserve_play uses a common
    shift to conditional log odds, matching the expected count only. Each of
    'slots' anonymous candidates has prior start probability 'unlisted'.
    Explicit starter/out overrides are certain, reserve excludes a start while
    retaining the supplied participation probability before reconciliation.
    """
    if type(slots) is not int or slots < 1 or not 0 <= unlisted <= 1:
        raise ValueError("invalid roster size or outside probability")
    news = {} if news is None else news
    if not news.keys() <= priors.keys():
        raise ValueError("unknown participant")
    values = []
    for player, (p, c) in priors.items():
        if not player or not isinstance(player, str) or not (0 <= p <= 1 and 0 <= c <= 1):
            raise ValueError("invalid participant or prior")
        if player in news:
            opts = {"starter": (1.0, 1.0), "out": (0.0, 0.0), "reserve": (p, 0.0)}
            if news[player] not in opts:
                raise ValueError("invalid role")
            p, c = opts[news[player]]
        values.append((p, c))
    if slots > len(priors) and not unlisted:
        raise ValueError("too few candidates")
    extended = values + [(1.0, unlisted)] * slots
    starts = (
        _fixed(extended, slots) if preserve_play else _exact([p * c for p, c in extended], slots)
    )
    if not isfinite(fsum(starts)) or abs(fsum(starts) - slots) > 1e-9:
        raise ArithmeticError("unstable starter probabilities")
    result = {}
    for i, (player, (p, c)) in enumerate(zip(priors, values, strict=True)):
        s = starts[i]
        if preserve_play:
            bench = p - s
            absent = 1 - p
        else:
            # Conditional on not starting, the two other outcomes retain their odds.
            b, a = p * (1 - c), 1 - p
            bench = (1 - s) * b / (b + a) if b + a else 0.0
            absent = (1 - s) * a / (b + a) if b + a else 0.0
        result[player] = Role(s, bench, absent)
    return result, fsum(starts[len(values) :])
