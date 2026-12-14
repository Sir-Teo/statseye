"""Recency-weighted empirical thresholds for a single subject and statistic."""

from math import exp2, isfinite


class ThresholdHistory:
    """Update on released observations. Each step is one appearance, not a day."""

    def __init__(self, half_life: float = 12, prior_weight: float = 4):
        if not isfinite(half_life) or half_life <= 0:
            raise ValueError("positive finite half-life required")
        if not isfinite(prior_weight) or prior_weight <= 0:
            raise ValueError("positive finite prior weight required")
        self._decay = exp2(-1 / half_life)
        self._prior_weight = prior_weight
        self._weights: dict[float, float] = {}
        self._last = -float("inf")

    def update(self, released_at: float, value: float) -> None:
        """Add a finite observation with an increasing numeric release time."""
        if not isfinite(released_at) or released_at <= self._last or not isfinite(value):
            raise ValueError("invalid observation or out-of-order release")
        self._last = released_at
        w = {v: c * self._decay for v, c in self._weights.items()}
        w[value] = w.get(value, 0.0) + 1
        self._weights = w

    def probability(self, as_of: float, threshold: float, prior: float) -> float:
        """Probability of at least the threshold, shrunk toward a supplied prior."""
        if not isfinite(as_of) or as_of < self._last:
            raise ValueError("cannot forecast before the most recent update")
        if not isfinite(threshold) or not 0 <= prior <= 1:
            raise ValueError("invalid strike or prior")
        hits = sum(c for v, c in self._weights.items() if v >= threshold)
        total = sum(self._weights.values())
        return (hits + self._prior_weight * prior) / (total + self._prior_weight)
