"""Recent paired performance relative to expectations, in release order."""

from collections import deque
from math import isfinite
from numbers import Real

import numpy as np

from statseye.core import identifier, instant


class RelativeForm:
    """Track vector differences from a two-sided event, with opposite signs.

    Use one model per population. Supply scaled first-minus-second statistics
    net of any expected advantage. Rebuild after revisions. The caller owns
    deduplication and decides whether a release is sufficiently complete.
    """

    def __init__(self, features, *, window=15, strength=5.0):
        if any(type(n) is not int or n <= 0 for n in (features, window)):
            raise ValueError("expected positive feature and window sizes")
        if (
            isinstance(strength, bool)
            or not isinstance(strength, Real)
            or not isfinite(strength)
            or strength < 0
        ):
            raise ValueError("invalid shrinkage")
        self._window = window
        self._features = features
        self._strength = float(strength)
        self._clock = None
        self._rows = {}

    def _check(self, first, second, at):
        t = instant(at)
        if identifier(first) == identifier(second):
            raise ValueError("expected distinct participants")
        if self._clock is not None and self._clock > t:
            raise ValueError("history contains later results")
        return t

    def observe(self, first, second, balance, *, issued_at, available_at):
        """Consume a released vector, once for the pair."""
        t = self._check(first, second, available_at)
        x = np.array(balance, dtype=float, copy=True)
        if t <= instant(issued_at) or x.shape != (self._features,) or not np.isfinite(x).all():
            raise ValueError("invalid release or balance")
        for key, value in ((first, x), (second, -x)):
            if key not in self._rows:
                self._rows[key] = deque(maxlen=self._window)
            self._rows[key].append(value)
        self._clock = t

    def difference(self, first, second, *, at):
        """First participant's shrunk recent mean minus the second's."""
        self._check(first, second, at)

        def mean(key):
            rows = self._rows.get(key)
            if not rows:
                return np.zeros(self._features)
            return np.sum(rows, axis=0) / (len(rows) + self._strength)

        return mean(first) - mean(second)
