"""Categorical forecast probabilities from delayed observations of nested groups."""

from collections.abc import Sequence
from math import isfinite
from numbers import Real

from .core import identifier, instant


class Backoff:
    """One stream per target, horizon and population. No third-party dependencies.

    The first forecast is a global histogram with a symmetric prior. Each
    finer group uses its parent's proportions as pseudo-counts. The caller
    freezes the context at issue and supplies one observation per question,
    ordered by its actual release. Rebuild to account for revisions.
    """

    def __init__(self, classes: Sequence[str], *, strength=30.0, prior=1.0):
        if isinstance(classes, str) or len(classes) < 2:
            raise ValueError("expected multiple outcome classes")
        self.classes = tuple(identifier(k) for k in classes)
        if len(set(self.classes)) != len(self.classes):
            raise ValueError("duplicate class")
        if not all(
            isinstance(x, Real) and not isinstance(x, bool) and isfinite(x) and 1e-100 <= x <= 1e100
            for x in (strength, prior)
        ):
            raise ValueError("invalid pseudo-counts")
        self._strength = float(strength)
        self._prior = float(prior)
        self._counts = {}
        self._clock = None

    def _keys(self, context):
        if not isinstance(context, (tuple, list)):
            raise ValueError("expected a path of group names")
        path = tuple(identifier(k) for k in context)
        return [path[:i] for i in range(len(path) + 1)]

    def observe(self, context, outcome, *, issued_at, available_at):
        release = instant(available_at)
        if release <= instant(issued_at) or (self._clock is not None and release < self._clock):
            raise ValueError("invalid release time")
        index = self.classes.index(outcome)
        for key in self._keys(context):
            counts = self._counts.setdefault(key, [0] * len(self.classes))
            counts[index] += 1
        self._clock = release

    def forecast(self, context, *, at):
        """Return probabilities at every resolution, starting with the global rate."""
        cutoff = instant(at)
        if self._clock is not None and cutoff < self._clock:
            raise ValueError("history contains later releases")
        n = len(self.classes)
        levels = []
        p = (1 / n,) * n
        for key in self._keys(context):
            values = self._counts.get(key)
            if values is not None:
                weight = self._strength if key else self._prior * n
                total = sum(values) + weight
                p = tuple((x + weight * y) / total for x, y in zip(values, p, strict=True))
            levels.append(p)
        return tuple(levels)
