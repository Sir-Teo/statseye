"""What one player did lately, against what is usual, as facts of the next contest.

Some players decide more than the final score shows: a starting pitcher, for one. Their own
work is a better guide. ``Record`` keeps how much each did and how well, forgets it slowly,
and pulls a short record towards the usual. It knows no sport.

    record = Record(half=1000, prior=500)
    record.add("p1", at, much=25, good=pitching(strikeouts=8, walks=1, hit=0, homers=0))
    record.factors("p1", "p2", at, usual=5)      # {"record": ..., "unknown": ...}

The caller owns the clock: add a contest once it is out, and in time order.
"""

from collections.abc import Hashable
from math import isfinite

DAY = 86400.0


def pitching(strikeouts: float, walks: float, hit: float, homers: float) -> float:
    """What a pitcher does alone, in runs saved over nine innings' weights."""
    return (2 * strikeouts - 3 * (walks + hit) - 13 * homers) / 9


class Record:
    """``half`` is the days after which work counts half, ``prior`` how much usual work is
    mixed in, in the same unit as ``much``."""

    def __init__(self, half: float, prior: float):
        if not (isfinite(half) and isfinite(prior) and half > 0 and prior > 0):
            raise ValueError("half and prior are above zero")
        self.half, self.prior = half * DAY, prior
        self._held: dict[Hashable, tuple[float, float, float]] = {}
        self._much, self._good = 1e-9, 0.0

    def _now(self, who: Hashable, at: float) -> tuple[float, float, float, float]:
        much, good, then = self._held.get(who, (0.0, 0.0, at))
        old = 0.5 ** (max(0.0, at - then) / self.half)
        return much * old, good * old, then, old

    def add(self, who: Hashable, at: float, much: float, good: float) -> None:
        """Take in one contest: how much the player did, and how good all of it was."""
        if not (isfinite(at) and isfinite(much) and isfinite(good) and much > 0):
            raise ValueError("a player did more than nothing, at a time")
        self._much, self._good = self._much + much, self._good + good
        n, s, then, _ = self._now(who, at)
        self._held[who] = n + much, s + good, max(at, then)

    def ask(self, who: Hashable, at: float) -> tuple[float, float]:
        """How much better than usual per try, and how little is known, from 0 to 1."""
        n, s, _, _ = self._now(who, at)
        return (s - n * self._good / self._much) / (n + self.prior), self.prior / (n + self.prior)

    def factors(self, home: Hashable, away: Hashable, at: float, usual: float = 1.0) -> dict:
        """Home less away, as a contest's factors. ``usual`` is the work of one contest."""
        (good, less), (bad, more) = self.ask(home, at), self.ask(away, at)
        return {"record": (good - bad) * usual, "unknown": less - more}
