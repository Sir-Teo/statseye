"""What is certain, whatever happens in the games left, as against what no draw happened to show.

A simulated chance of one is not a proof. These are. They look at every
way the remaining games can be won and lost, and use no probability.
Where two teams could end level they count the tie against whoever wants
the claim, so a claim made here holds however the tie-breaks fall.

Which teams can all finish with so many wins is a question of sharing
out the games between them: a set of teams can, exactly when no part of
the set needs more wins than there are games for that part to win.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np

from ..future import Unsupported
from .snapshot import Result

LARGEST = 20
"""The most rivals in one group whose every combination is looked at."""


@dataclass(frozen=True, slots=True)
class Claim:
    """What is certain about a team finishing in the first places of its group."""

    team: str
    place: int
    group: str
    status: str
    """``clinched``, ``eliminated`` or ``open``. Open also covers what only a tie-break settles."""
    won: int
    left: int
    guarantee: int | None
    """The fewest final wins with which it finishes there for certain, or None where none do."""
    best: int
    """The wins it ends with if it wins every game left."""

    @property
    def number(self) -> int | None:
        """Wins still needed to be certain, whatever anyone else does."""
        return None if self.guarantee is None else max(0, self.guarantee - self.won)

    def to_dict(self) -> dict:
        return {
            "team": self.team,
            "place": self.place,
            "group": self.group,
            "status": self.status,
            "won": self.won,
            "left": self.left,
            "guarantee": self.guarantee,
            "number": self.number,
            "best": self.best,
            "proof": "every way the remaining games can go, with ties counted against the claim",
        }

    def __str__(self):
        told = f"{self.team} to finish in the first {self.place} of {self.group}: {self.status}"
        if self.status == "open" and self.guarantee is not None:
            told += f", certain with {self.guarantee} wins ({self.number} more)"
        elif self.status == "open":
            told += ", not in its own hands"
        return told


class _Race:
    """One team against the others of its group, with what each has and what is left."""

    def __init__(self, season, team: str):
        competition = season.competition
        ranking = competition.ranking
        if ranking is None:
            raise Unsupported(competition.capabilities()["ranking"]["why"])
        if ranking.order != "pct" or competition.draws:
            raise Unsupported("certainty is worked out for tables ordered by wins, without draws")
        audit = season.audit()
        if audit.short or audit.over:
            raise Unsupported("games are owed and not listed, so nothing is certain yet")
        self.team = competition.team(team).id
        table = season.table()
        left = [f for f in season.remaining]
        for f in left:
            if not set(f.sides) <= set(competition.ids):
                raise Unsupported(f"{f.id}: it is not known who plays")
        played = {t: row.played for t, row in table.items()}
        for f in left:
            for side in f.sides:
                played[side] += 1
        if len(set(played.values())) != 1:
            raise Unsupported("the teams will not all have played as many games")
        self.group, members = next(
            (g, m) for g, m in competition.groups(ranking.level).items() if self.team in m
        )
        self.rivals = [t for t in members if t != self.team]
        if len(self.rivals) > LARGEST:
            raise Unsupported(f"a group has at most {LARGEST + 1} teams here")
        at = {t: i for i, t in enumerate(self.rivals)}
        n = len(self.rivals)
        self.won = table[self.team].won
        self.has = np.array([table[t].won for t in self.rivals])
        self.left = sum(self.team in f.sides for f in left)
        # Games of each rival with the team, with another rival and with anyone else.
        mine, each, others = np.zeros(n, int), np.zeros((n, n), int), np.zeros(n, int)
        for f in left:
            inside = [at[s] for s in f.sides if s in at]
            if self.team in f.sides:
                for i in inside:
                    mine[i] += 1
            elif len(inside) == 2:
                each[inside[0], inside[1]] += 1
                each[inside[1], inside[0]] += 1
            elif inside:
                others[inside[0]] += 1
        masks = np.arange(1 << n)
        self.size = np.zeros(len(masks), int)
        self.within = np.zeros(len(masks), int)
        self.touching = np.zeros(len(masks), int)
        self.mine = np.zeros(len(masks), int)
        self.members = [(masks >> i) & 1 == 1 for i in range(n)]
        for i in range(n):
            # Add one rival to every set of those before it.
            low, high = slice(0, 1 << i), slice(1 << i, 2 << i)
            near = np.zeros(1 << i, int)
            for j in range(i):
                near += each[i, j] * self.members[j][low]
            self.size[high] = self.size[low] + 1
            self.within[high] = self.within[low] + near
            self.touching[high] = self.touching[low] + each[i].sum() + others[i] - near
            self.mine[high] = self.mine[low] + mine[i]

    def _sum(self, values):
        total = np.zeros(len(self.size), int)
        for i, value in enumerate(values):
            total[1 << i : 2 << i] = total[: 1 << i] + value
        return total

    def _whole(self, fine):
        """The sets of which every part is fine."""
        fine = fine.copy()
        for i in range(len(self.rivals)):
            inside = self.members[i]
            fine[inside] &= fine[~inside]
        return fine

    def reach(self, wins: int) -> int:
        """The most rivals that can all finish with at least as many wins, if the team has so many."""
        lost = self.left - (wins - self.won)
        needs = self._sum(np.maximum(wins - self.has, 0))
        room = self.touching + np.minimum(lost, self.mine)
        return int(self.size[self._whole(needs <= room)].max())

    def held(self, wins: int) -> int:
        """The most rivals that can all finish with no more wins, if the team wins out."""
        room = wins - self.has
        fine = self._sum(np.where(room < 0, -(10**6), room)) >= self.within
        return int(self.size[self._whole(fine)].max())


def certain(season, team: str, place: int) -> Claim:
    """Whether a team is sure to finish in the first places of its group, or sure not to.

    ``guarantee`` is the answer to how many wins make it certain. It is
    worked out from every way the games left can go.
    """
    race = _Race(season, team)
    if type(place) is not int or not 1 <= place <= len(race.rivals):
        raise ValueError(f"a place is a whole number from 1 to {len(race.rivals)}")
    best = race.won + race.left
    guarantee = None
    for wins in range(best, race.won - 1, -1):
        # Certain when no way of going leaves as many rivals level or above as there are places.
        if race.reach(wins) >= place:
            break
        guarantee = wins
    if guarantee == race.won:
        status = "clinched"
    elif race.held(best) < len(race.rivals) - (place - 1):
        status = "eliminated"
    else:
        status = "open"
    return Claim(race.team, place, race.group, status, race.won, race.left, guarantee, best)


def combinations(season, team: str, place: int, fixtures) -> tuple[dict, ...]:
    """Every way some games can go, and whether a team is then certain of a place.

    For the results that would settle it tonight. ``status`` is as in
    ``certain``, after those results and before any other.
    """
    from dataclasses import replace

    fixtures = [season.fixture(id) for id in fixtures]
    if len(fixtures) > 10:
        raise ValueError("at most ten games at once")
    for f in fixtures:
        if not f.remaining or f not in season.remaining:
            raise ValueError(f"{f.id} is not still to come")
    found = []
    for ways in product((1, -1), repeat=len(fixtures)):
        ended = {
            f.id: replace(f, status="settled", result=Result(way), basis="hypothetical")
            for f, way in zip(fixtures, ways, strict=True)
        }
        after = replace(season, fixtures=tuple(ended.get(f.id, f) for f in season.fixtures))
        winners = {
            f.id: f.home if way > 0 else f.away for f, way in zip(fixtures, ways, strict=True)
        }
        found.append({"winners": winners, "status": certain(after, team, place).status})
    return tuple(found)


__all__ = ["Claim", "certain", "combinations"]
