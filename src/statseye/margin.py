"""A symmetric, discrete model of the difference between two integer scores."""

from dataclasses import dataclass
from math import ceil, exp, fsum, isfinite, log


@dataclass(frozen=True, slots=True)
class MarginLaw:
    """A Gaussian tilt with sport-specific weights for absolute margins.

    The last weight applies to the whole remaining tail up to the bound.
    A zero first weight forbids draws. Location is in points, and need not
    equal the mean after weighting. Use the same units for all arguments.
    """

    scale: float
    bound: int
    weights: tuple[float, ...] = (1.0,)

    def __post_init__(self):
        object.__setattr__(self, "weights", tuple(self.weights))
        if (
            not isfinite(self.scale)
            or self.scale <= 0
            or type(self.bound) is not int
            or self.bound < 1
            or not 1 <= len(self.weights) <= self.bound + 1
            or self.weights[-1] <= 0
            or not all(isfinite(w) and w >= 0 for w in self.weights)
            or not all(w > 0 for w in self.weights[1:])
        ):
            raise ValueError("invalid margin law")

    @property
    def support(self):
        return range(-self.bound, self.bound + 1)

    def weight(self, margin: int) -> float:
        return self.weights[min(abs(margin), len(self.weights) - 1)]

    def pmf(self, location: float) -> tuple[float, ...]:
        """Return mass in increasing score-difference order, including zero."""
        return self._normalize(self._log_mass(location))

    def _log_mass(self, location):
        if not isfinite(location) or abs(location) > self.bound:
            raise ValueError("location outside support")
        return [
            log(w) - 0.5 * ((x - location) / self.scale) ** 2
            if (w := self.weight(x))
            else -float("inf")
            for x in self.support
        ]

    @staticmethod
    def _normalize(values, target=1.0):
        peak = max(values)
        if not isfinite(peak):
            raise ValueError("margin scale outside numerical range")
        raw = [exp(v - peak) for v in values]
        total = fsum(raw)
        return tuple(p / total * target for p in raw)

    def over(self, location: float, threshold: float) -> float:
        """Strict exceedance. For an integer line, the push is separate."""
        if not isfinite(threshold):
            raise ValueError("invalid threshold")
        return fsum(
            p for x, p in zip(self.support, self.pmf(location), strict=True) if x > threshold
        )

    def outcomes(self, location: float) -> tuple[float, float, float]:
        """Return (away, draw, home), including a zero draw when forbidden."""
        p = self.pmf(location)
        return fsum(p[: self.bound]), p[self.bound], fsum(p[self.bound + 1 :])

    def locate(self, probability: float) -> float:
        """Invert unconditional home win probability within the supported range."""
        lo, hi = -float(self.bound), float(self.bound)
        if not 0 < probability < 1 or not self.over(lo, 0) <= probability <= self.over(hi, 0):
            raise ValueError("unreachable win probability")
        for _ in range(55):
            center = (lo + hi) / 2
            if self.over(center, 0) < probability:
                lo = center
            else:
                hi = center
        return (lo + hi) / 2

    def reconcile(self, location: float, outcomes: tuple[float, float, float]) -> tuple[float, ...]:
        """Preserve external (away, draw, home) odds and conditional score shapes."""
        if (
            len(outcomes) != 3
            or not all(isfinite(v) and 0 <= v <= 1 for v in outcomes)
            or abs(fsum(outcomes) - 1) > 1e-12
        ):
            raise ValueError("invalid outcome probabilities")
        away, draw, home = outcomes
        if draw and not self.weights[0]:
            raise ValueError("draw unsupported")
        # Normalize each side in log space, including deep underdogs.
        values = self._log_mass(location)
        return (
            *self._normalize(values[: self.bound], away),
            draw,
            *self._normalize(values[self.bound + 1 :], home),
        )


class MarginHistory:
    """Fixed-memory histogram for one competition and one base model.

    Call observe once per released outcome with the original forecast location.
    The caller owns time ordering, event deduplication and revision replay.
    Only merge disjoint histories with the same underlying rating model.
    """

    def __init__(self, base: MarginLaw):
        self._base = base
        self._cap = min(base.bound, ceil(3 * base.scale))
        self._observed = [0] * (self._cap + 1)
        self._expected = [0.0] * (self._cap + 1)

    def __len__(self):
        return sum(self._observed)

    def observe(self, location: float, margin: int) -> None:
        """Record a final integer margin in the same orientation as location."""
        if (
            type(margin) is not int
            or abs(margin) > self._base.bound
            or not self._base.weight(margin)
        ):
            raise ValueError("unsupported margin")
        p = self._base.pmf(location)
        self._observed[min(abs(margin), self._cap)] += 1
        for x, prob in zip(self._base.support, p, strict=True):
            self._expected[min(abs(x), self._cap)] += prob

    def merge(self, other: "MarginHistory") -> None:
        """Add another partition without mutating the source."""
        if self is other or self._base != other._base:
            raise ValueError("incompatible histories")
        for i in range(self._cap + 1):
            self._observed[i] += other._observed[i]
            self._expected[i] += other._expected[i]

    def freeze(self) -> MarginLaw:
        """Produce immutable weights, keeping sparse bins close to the prior."""
        if not len(self):
            return self._base
        weights = tuple(
            self._base.weight(i) * min(10.0, max(0.1, (n + 5) / (self._expected[i] + 5)))
            for i, n in enumerate(self._observed)
        )
        return MarginLaw(self._base.scale, self._base.bound, weights)
