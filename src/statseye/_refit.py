"""When to relearn the settings of a sport during a replay."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

GROW = 1.25
"""Regular fits follow 25% growth in released results. See W646."""

T = TypeVar("T")


@dataclass(slots=True)
class Refits:
    """Advance through a release-ordered history, one forecast cutoff at a time.

    A first draw or non-finish can enable an outcome that had zero probability.
    Fit once more when it arrives, keeping the usual growth milestones intact.
    """

    _checked: int = 0
    _regular: int = 0
    _seen: bool = False

    def due(self, results: Sequence[T], released: int, special: Callable[[T], bool]) -> bool:
        if not self._checked <= released <= len(results):
            raise ValueError("released results must form a growing prefix of the history")
        first = not self._seen and any(special(results[i]) for i in range(self._checked, released))
        self._checked = released
        self._seen |= first
        if not self._regular or released >= GROW * self._regular:
            self._regular = released
            return True
        return first
