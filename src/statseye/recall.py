"""What two sides have shown against each other, and what each has shown lately.

A strength rating treats every past game alike once it is learned. Two things escape it: a
side that keeps doing better against one opponent than their ratings say, and a side that has
just done better than expected. ``Recall`` keeps both as small sums of surprises, for any
sport, and gives them as factors for ``statseye.skill``. A surprise is the result less the
chance that was given to it, so a favourite that wins adds little. Where a past game had a
closing price, how far that lay from the chance given is kept the same way.

Times are in seconds. A result counts only from the time it is given as ready.
"""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import log

DAY = 86400.0


@dataclass
class Recall:
    recent: float = 14.0
    """Days that count as lately."""
    longer: float = 60.0
    away: float = 45.0
    """Days without a game that count as a lay-off."""
    _met: dict = field(default_factory=lambda: defaultdict(lambda: [0.0, 0.0, 0]))
    _past: dict = field(default_factory=lambda: defaultdict(deque))
    _waiting: list = field(default_factory=list)
    _count: int = 0

    def add(self, home, away, chance, came, at, ready, price=None):
        """Tell of a game at ``at``: the chance the home side was given, and what came of it
        (1 a win, 0 a loss, one half a draw). ``price`` is the closing chance of that same
        game, if it had one. It is held back until ``ready``."""
        if price is not None and not 0 <= price <= 1:
            raise ValueError("a price is a chance from 0 to 1")
        if not 0 <= chance <= 1 or not 0 <= came <= 1 or not ready >= at:
            raise ValueError("a chance and a result from 0 to 1, ready no sooner than the game")
        self._count += 1
        heappush(self._waiting, (
            ready, self._count, home, away, came - chance,
            0.0 if price is None else price - chance, at))

    def factors(self, home, away, at, cut):
        """The sums for a game at ``at`` from what was ready by ``cut``, home less away.

        Ask in order of ``cut``.
        """
        while self._waiting and self._waiting[0][0] <= cut:
            _, _, h, a, gap, priced, then = heappop(self._waiting)
            pair = self._met[(h, a) if h <= a else (a, h)]
            pair[0] += gap if h <= a else -gap
            pair[1] += priced if h <= a else -priced
            pair[2] += 1
            self._past[h].append((then, gap, priced))
            self._past[a].append((then, -gap, -priced))
        turn = 1 if home <= away else -1
        total, priced, n = self._met.get(
            (home, away) if home <= away else (away, home), (0.0, 0.0, 0))
        h, a = self._side(home, at), self._side(away, at)
        names = ("lately", "longer", "played", "layoff", "priced_lately", "priced_longer")
        return dict(met=turn * total / (1 + n), priced_met=turn * priced / (1 + n),
                    **{k: x - y for k, x, y in zip(names, h, a, strict=True)})

    def _side(self, who, at):
        past = self._past.get(who)
        while past and at - past[0][0] > max(self.longer, self.away) * DAY:
            past.popleft()
        if not past:
            return 0.0, 0.0, 0.0, 1.0, 0.0, 0.0
        near = [x for x in past if at - x[0] <= self.recent * DAY]
        far = [x for x in past if at - x[0] <= self.longer * DAY]
        mean = lambda held, i: sum(x[i] for x in held) / (3 + len(held))  # noqa: E731
        return (mean(near, 1), mean(far, 1), log(1 + len(near)),
                float(at - max(x[0] for x in past) > self.away * DAY),
                mean(near, 2), mean(far, 2))
