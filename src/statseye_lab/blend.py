"""Constant-size online least squares over a baseline and two competing forecasts."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from statseye.core import identifier, instant


def _prob(v):
    if type(v) not in (int, float) or not 0 <= v <= 1:
        raise ValueError("expected a probability")
    return v


@dataclass(frozen=True, slots=True)
class Candidates:
    at: datetime
    group: str
    anchor: float
    first: float
    second: float

    def __post_init__(self):
        object.__setattr__(self, "at", instant(self.at))
        identifier(self.group)
        for v in (self.anchor, self.first, self.second):
            _prob(v)


@dataclass(slots=True)
class _Fit:
    aa: float = 0.0
    ab: float = 0.0
    bb: float = 0.0
    ay: float = 0.0
    by: float = 0.0

    def add(self, a, b, y):
        self.aa += a * a
        self.ab += a * b
        self.bb += b * b
        self.ay += a * y
        self.by += b * y

    def solve(self, penalty, prior=(0.0, 0.0)):
        # The strictly convex minimum lies in the interior or on one of three edges.
        aa, ab, bb = self.aa + penalty, self.ab, self.bb + penalty
        ay, by = self.ay + penalty * prior[0], self.by + penalty * prior[1]
        det = aa * bb - ab * ab
        x, y = (bb * ay - ab * by) / det, (aa * by - ab * ay) / det
        if x >= 0 and y >= 0 and x + y <= 1:
            return x, y

        def clip(v):
            return max(0.0, min(1.0, v))

        def loss(pair):
            a, b = pair
            return a * a * aa + 2 * a * b * ab + b * b * bb - 2 * (a * ay + b * by)

        t = clip((ay - by + bb - ab) / (aa + bb - 2 * ab))
        return min(((clip(ay / aa), 0.0), (0.0, clip(by / bb)), (t, 1 - t)), key=loss)


class Blend:
    """Update only on released, previously issued forecasts, once per question.

    Use one instance per target and horizon. The caller owns identifiers,
    deduplication and replay after revisions. Missing targets do not update.
    """

    def __init__(self, *, penalty=0.01, group_penalty=0.02):
        if any(
            type(v) not in (int, float) or not isfinite(v) or v < 1e-9
            for v in (penalty, group_penalty)
        ):
            raise ValueError("invalid ridge penalty")
        self._penalty = penalty
        self._group_penalty = group_penalty
        self._global = _Fit()
        self._groups = {}
        self._through = None

    def learn(self, candidates: Candidates, actual, *, available_at):
        at = instant(available_at)
        if candidates.at >= at or (self._through is not None and self._through > at):
            raise ValueError("out-of-order feedback")
        p = candidates.anchor
        args = (candidates.first - p, candidates.second - p, _prob(actual) - p)
        self._global.add(*args)
        self._groups.setdefault(candidates.group, _Fit()).add(*args)
        self._through = at

    def weights(self, at, group=None):
        at = instant(at)
        if self._through is not None and at < self._through:
            raise ValueError("feedback after cutoff")
        global_fit = self._global.solve(self._penalty)
        if group is None or identifier(group) not in self._groups:
            return global_fit
        return self._groups[group].solve(self._group_penalty, global_fit)

    def predict(self, candidates: Candidates):
        a, b = self.weights(candidates.at, candidates.group)
        return min(
            1.0,
            max(
                0.0,
                (1 - (a + b)) * candidates.anchor + a * candidates.first + b * candidates.second,
            ),
        )
