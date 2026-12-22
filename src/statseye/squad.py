"""Who is expected to take part, and for how much of the contest, from past line-ups.

Works for any sport in which a side is made of people who share a floor, a pitch or a
clock. A person's usual time is averaged over the contests they were not ruled out of, so
one who is hurt keeps their weight for the day they return. The caller feeds it only what
was public by then.

    squad = Squad(floor=240, most=40, rates={"pts": 0.47, "ast": 0.11})
    squad.played("BOS", {"p1": (36, [30, 8]), ...}, ruled_out={"p9"})
    shares = squad.expected("BOS", {"p1": 0.57})     # p1 is questionable
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping

import numpy as np


def share(times: Mapping[str, float], floor: float, most: float, stretch: float = 1.6) -> dict:
    """Scale usual times to a full floor. Nobody is stretched past ``most``.

    Somebody whose usual time is past it already keeps that time.
    """
    out = dict(times)
    if not sum(out.values()):
        return {}
    for _ in range(4):
        free = {p: x for p, x in out.items() if x < most}
        left = floor - sum(x for x in out.values() if x >= most)
        total = sum(free.values())
        if not total:
            break
        k = min(left / total, stretch)
        for p, x in free.items():
            out[p] = min(most, x * k)
        if abs(sum(out.values()) - floor) < floor / 480:
            break
    return out


class Squad:
    """Each person's side, usual time and rates, as they stand."""

    def __init__(self, floor: float, most: float, rates: Mapping[str, float] | None = None, *,
                 memory: float = 0.12, half: float = 900.0, prior: float = 300.0,
                 camp: float = 8.0, least: float = 1.0):
        self.floor, self.most, self.memory = floor, most, memory
        self.names = tuple(rates or ())
        """What is counted of each person, with ``rates`` the usual amount per unit of time."""
        self._usual = np.array([float(v) for v in (rates or {}).values()])
        self.half, self.prior, self.camp, self.least = half, prior, camp, least
        self.side_of: dict[str, str] = {}
        self.times: dict[str, float] = {}
        self._games: dict[str, int] = {}
        self._sums = defaultdict(lambda: np.zeros(len(self.names) + 1))
        self._squad = defaultdict(set)

    def join(self, who: str, side: str) -> None:
        """Put a person with a side, as a trade, a report or an appearance shows."""
        old = self.side_of.get(who)
        if old != side:
            self._squad[old].discard(who)
            self._squad[side].add(who)
            self.side_of[who] = side

    def rate(self, who: str) -> np.ndarray:
        """What a person does per unit of time beyond the usual, held back while little is seen."""
        s = self._sums[who] if who in self._sums else np.zeros(len(self.names) + 1)
        return (s[1:] + self.prior * self._usual) / (s[0] + self.prior) - self._usual

    def expected(self, side: str, playing: Mapping[str, float] | None = None) -> dict[str, float]:
        """Times expected of a side. ``playing`` has the chance that each doubtful one plays."""
        held = {}
        for p in sorted(self._squad[side]):
            x = self.times.get(p, 0.0) * (playing or {}).get(p, 1.0)
            if x > self.least:
                held[p] = x
        return share(held, self.floor, self.most)

    def usual(self, side: str, there: Mapping[str, float]) -> dict[str, float]:
        """The usual times of those who did take part, sharing a full floor.

        A newcomer counts for the time they were given. Actual times are not used for the
        others, since a one-sided contest changes them.
        """
        for p, x in there.items():
            self.join(p, side)
            self.times.setdefault(p, float(x))
        return share({p: max(self.least, self.times[p]) for p in sorted(there)},
                     self.floor, self.most)

    def camped(self, side: str, people: Iterable[str]) -> None:
        """Seen with a side in preparation. It says where they are, and nothing of how good."""
        for p in people:
            self.join(p, side)
            self.times.setdefault(p, self.camp)

    def played(self, side: str, lines: Mapping[str, tuple], ruled_out: Iterable[str] = ()) -> None:
        """Take in a finished contest: each one's time and counts, and who had been ruled out."""
        for p, (time, counts) in lines.items():
            self.join(p, side)
            old = self.times.get(p)
            n = self._games[p] = self._games.get(p, 0) + 1
            weight = max(self.memory, 1 / (n + 1))
            self.times[p] = time if old is None else old + weight * (time - old)
            if self.names:
                self._sums[p] *= 0.5 ** (time / self.half)
                self._sums[p] += np.r_[time, counts]
        for p in self._squad[side] - set(lines) - set(ruled_out):
            self.times[p] = self.times.get(p, 0.0) * (1 - self.memory * 1.5)

    def factors(self, home: Mapping[str, float], away: Mapping[str, float]) -> dict[str, float]:
        """What the two sides' people usually do in these times, home less away."""
        x = np.zeros(len(self.names))
        for people, sign in ((home, 1), (away, -1)):
            for p, time in people.items():
                x += sign * time * self.rate(p)
        return dict(zip(self.names, map(float, x), strict=True))
