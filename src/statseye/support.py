"""Feature support from released examples, for use with a frozen model (fit extra)."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class FeatureRange:
    """Column-wise limits in input units. Merge only rows eligible for the same fit."""

    low: tuple[float, ...]
    high: tuple[float, ...]

    def __post_init__(self):
        lo, hi = np.asarray(self.low, dtype=float), np.asarray(self.high, dtype=float)
        if (
            lo.ndim != 1
            or not lo.size
            or hi.shape != lo.shape
            or not np.isfinite(lo).all()
            or not np.isfinite(hi).all()
            or np.any(lo > hi)
        ):
            raise ValueError("expected ordered, finite limits for every column")
        object.__setattr__(self, "low", tuple(lo.tolist()))
        object.__setattr__(self, "high", tuple(hi.tolist()))

    @classmethod
    def fit(cls, features):
        """Call on training rows only, after release and missing-target filters."""
        x = np.asarray(features, dtype=float)
        if x.ndim != 2 or not len(x) or not x.shape[1] or not np.isfinite(x).all():
            raise ValueError("expected nonempty finite training data")
        return cls(tuple(x.min(axis=0)), tuple(x.max(axis=0)))

    def merge(self, other):
        if not isinstance(other, FeatureRange) or len(self.low) != len(other.low):
            raise ValueError("incompatible feature ranges")
        return FeatureRange(
            tuple(np.minimum(self.low, other.low)), tuple(np.maximum(self.high, other.high))
        )

    def transform(self, features, *, mode="constant"):
        """Copy features and fix unobserved variation in locally constant columns.

        In mode 'clip', also clamp varying columns to their local training range.
        Use only when the corresponding frozen model expects this feature order.
        """
        x = np.asarray(features, dtype=float)
        if x.ndim != 2 or x.shape[1] != len(self.low) or not np.isfinite(x).all():
            raise ValueError("expected a finite matrix matching the training columns")
        if mode == "clip":
            return np.clip(x, self.low, self.high)
        if mode != "constant":
            raise ValueError("expected constant or clip")
        return np.where(np.equal(self.low, self.high), self.low, x)
