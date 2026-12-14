"""Online uncertainty around an issued point forecast. Requires the fit extra."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from math import isfinite, log1p, sqrt

import numpy as np

from .core import identifier, instant

FEATURES = (
    "strength",
    "strength_sq",
    "experience",
    "idle",
    "rest_gap",
    "recent_error",
    "error_gap",
    "last_error",
)


@dataclass(frozen=True, slots=True)
class ScaleForecast:
    """Root-mean-square error estimates in the point model's original units."""

    expanding: float
    recent: float
    predicted: float
    samples: int
    multiplier: float
    contributions: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class _Issued:
    at: datetime
    season: str
    sides: tuple[str, str]
    location: float
    features: tuple[float, ...]
    variance: float


class ErrorModel:
    """One independent chronological stream per competition, point model and horizon.

    issue() freezes the design and scale used to learn from later residuals.
    Supply a final outcome once at its actual availability time. Replay the
    stream from the beginning to handle corrections.
    """

    def __init__(
        self,
        nominal: float,
        *,
        extra: tuple[str, ...] = (),
        penalty: float = 2000.0,
        half_life: float = 500.0,
    ):
        if not all(isfinite(x) and x > 0 for x in (nominal, penalty, half_life)):
            raise ValueError("invalid uncertainty parameters")
        self.extra = tuple(identifier(k) for k in extra)
        self.names = FEATURES + self.extra
        if len(set(self.names)) != len(self.names) or "intercept" in self.names:
            raise ValueError("duplicate feature")
        self._decay = 0.5 ** (1 / half_life)
        self._penalty = penalty
        self._nominal = nominal
        self._sum = self._discounted = 100.0 * nominal**2
        self._weight = 100.0
        self._n = 0
        self._clock = None
        self._seen = set()
        self._pending = {}
        self._team = {}
        size = len(self.names)
        self._xx = np.zeros((size, size))
        self._xy = np.zeros(size)
        self._x = np.zeros(size)
        self._y = 0.0
        self._fit = None

    def _time(self, at):
        at = instant(at)
        if self._clock is not None and at < self._clock:
            raise ValueError("time regression")
        return at

    def _context(self, season, side, at):
        state = self._team.get((season, side))
        if state is None:
            return (0.0, 14.0, 1.0, 1.0)
        n, latest, ewma, last = state
        return (log1p(n), min(14.0, (at - latest).total_seconds() / 86400), ewma, last)

    def _coefficients(self):
        if self._fit is None:
            if self._n < 100:
                self._fit = np.zeros_like(self._x), np.zeros_like(self._x), 1.0
            else:
                mean = self._x / self._n
                gram = self._xx - np.outer(self._x, mean)
                ridge = self._penalty * np.maximum(np.diag(gram) / self._n, 1e-6)
                beta = np.linalg.solve(gram + np.diag(ridge), self._xy - mean * self._y)
                self._fit = beta, mean, self._y / self._n
        return self._fit

    def issue(
        self,
        event: str,
        at: datetime,
        season: str,
        sides: tuple[str, str],
        location: float,
        features: Mapping[str, float] | None = None,
    ) -> ScaleForecast:
        at = self._time(at)
        event, season = identifier(event), identifier(season)
        if (
            isinstance(sides, str)
            or len(sides) != 2
            or identifier(sides[0]) == identifier(sides[1])
        ):
            raise ValueError("expected two distinct sides")
        if event in self._seen or not isfinite(location):
            raise ValueError("duplicate event or invalid location")
        features = {} if features is None else features
        if features.keys() != set(self.extra):
            raise ValueError("unexpected feature set")
        a, b = [self._context(season, s, at) for s in sides]
        strength = abs(location) / self._nominal
        design = (
            strength,
            strength**2,
            (a[0] + b[0]) / 2,
            (a[1] + b[1]) / 2,
            abs(a[1] - b[1]),
            (a[2] + b[2]) / 2,
            abs(a[2] - b[2]),
            (a[3] + b[3]) / 2,
            *(float(features[k]) for k in self.extra),
        )
        if not all(isfinite(v) for v in design):
            raise ValueError("invalid forecast features")
        variance = max(self._discounted / self._weight, 1e-12 * self._nominal**2)
        beta, mean, intercept = self._coefficients()
        parts = beta * (np.array(design) - mean)
        value = float(intercept + parts.sum())
        if not isfinite(value):
            raise ArithmeticError("invalid variance estimate")
        multiple = min(1.6, max(0.6, value))
        report = ScaleForecast(
            sqrt(self._sum / (100 + self._n)),
            sqrt(variance),
            sqrt(variance * multiple),
            self._n,
            multiple,
            (("intercept", float(intercept)), *zip(self.names, parts.tolist(), strict=True)),
        )
        self._pending[event] = _Issued(at, season, tuple(sides), float(location), design, variance)
        self._seen.add(event)
        self._clock = at
        return report

    def settle(self, event: str, available: datetime, margin: float):
        available = self._time(available)
        row = self._pending.get(event)
        if row is None or available <= row.at or not isfinite(margin):
            raise ValueError("invalid resolution")
        err = (float(margin) - row.location) ** 2
        if not isfinite(err):
            raise ValueError("invalid squared error")
        y = min(9.0, err / row.variance)
        x = np.asarray(row.features)
        self._xx += np.outer(x, x)
        self._xy += x * y
        self._x += x
        self._y += y
        self._fit = None
        self._n += 1
        self._sum += err
        self._weight = 1 + self._decay * self._weight
        self._discounted = err + self._decay * self._discounted
        for side in row.sides:
            key = (row.season, side)
            n, latest, ewma, last = self._team.get(key, (0, row.at, 1.0, 1.0))
            self._team[key] = (
                n + 1,
                max(latest, row.at),
                0.9 * ewma + 0.1 * y,
                y if row.at >= latest else last,
            )
        del self._pending[event]
        self._clock = available
