"""What is certain, whatever happens in the games left, as against what no draw happened to show.

A simulated chance of one is not a proof. These are. They look at every
way the remaining games can be won and lost, and use no probability.
Where two teams could end level they count the tie against whoever wants
the claim, so a claim made here holds however the tie-breaks fall.

Which teams can all finish with so many wins is a question of sharing
out the games between them: a set of teams can, exactly when no part of
the set needs more wins than there are games for that part to win.

A table that goes by points with draws has no such shortcut, so there
every way the last few games can go is counted one by one.
"""

from dataclasses import dataclass, replace
from itertools import product

import numpy as np

from ..future import Unsupported
from .snapshot import Result

LARGEST = 20
"""The most rivals in one group whose every combination is looked at."""
FEW = 12
"""The most games left in a table by points. Each can go three ways, so twelve go 531,441."""
TOGETHER = 10
"""The most games whose results are looked at together."""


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
    unit: str = "wins"
    """What the figures count: ``wins``, or ``points`` in a table that goes by them."""

    @property
    def number(self) -> int | None:
        """Wins, or points, still needed to be certain, whatever anyone else does."""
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
            "unit": self.unit,
            "proof": "every way the remaining games can go, with ties counted against the claim",
        }

    def __str__(self):
        told = f"{self.team} to finish in the first {self.place} of {self.group}: {self.status}"
        if self.status == "open" and self.guarantee is not None:
            told += f", certain with {self.guarantee} {self.unit} ({self.number} more)"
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


class _Ways:
    """Every way the games left in a table by points can go, and where each leaves one team."""

    def __init__(self, season, team: str):
        competition = season.competition
        ranking = competition.ranking
        if ranking.order != "points":
            raise Unsupported("certainty is not worked out where a draw counts as part of a win")
        audit = season.audit()
        if audit.short or audit.over:
            raise Unsupported("games are owed and not listed, so nothing is certain yet")
        self.team = competition.team(team).id
        self.group, members = next(
            (g, m) for g, m in competition.groups(ranking.level).items() if self.team in m
        )
        self.rivals = [t for t in members if t != self.team]
        left = season.remaining
        for f in left:
            if not set(f.sides) <= set(competition.ids):
                raise Unsupported(f"{f.id}: it is not known who plays")
        if len(left) > FEW:
            raise Unsupported(
                f"{len(left)} games are left. In a table by points certainty is worked out from "
                f"every way they can go, for at most {FEW}"
            )
        self.ways = (1, 0, -1) if competition.draws else (1, -1)
        win, level, loss = competition.points
        worth = {1: (win, loss), 0: (level, level), -1: (loss, win)}
        at = {t: i for i, t in enumerate([self.team, *self.rivals])}
        table = season.table()
        self.has = np.array([table[t].points(competition.points) for t in at], np.int32)
        self.left = sum(self.team in f.sides for f in left)
        self.best = int(self.has[0]) + win * self.left
        self.at = {f.id: n for n, f in enumerate(left)}
        # One axis for each game, and the teams last.
        self.total = np.broadcast_to(
            self.has, (len(self.ways),) * len(left) + (len(at),)
        ).copy()  # fmt: skip
        for n, f in enumerate(left):
            for side, t in enumerate(f.sides):
                if t in at:
                    shape = [1] * len(left)
                    shape[n] = len(self.ways)
                    got = np.array([worth[w][side] for w in self.ways], np.int32)
                    self.total[..., at[t]] += got.reshape(shape)

    def level(self):
        """In each way, how many rivals end level with the team or above it."""
        return (self.total[..., 1:] >= self.total[..., :1]).sum(-1)

    def above(self):
        return (self.total[..., 1:] > self.total[..., :1]).sum(-1)


def _by_points(season) -> bool:
    ranking = season.competition.ranking
    return ranking is not None and (ranking.order == "points" or season.competition.draws)


def _place(place, rivals) -> int:
    if type(place) is not int or not 1 <= place <= len(rivals):
        raise ValueError(f"a place is a whole number from 1 to {len(rivals)}")
    return place


def certain(season, team: str, place: int) -> Claim:
    """Whether a team is sure to finish in the first places of its group, or sure not to.

    ``guarantee`` is the answer to how many wins make it certain, or how
    many points. It is worked out from every way the games left can go.
    """
    if _by_points(season):
        return _certain(_Ways(season, team), place)
    race = _Race(season, team)
    _place(place, race.rivals)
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


def _certain(every: _Ways, place: int) -> Claim:
    _place(place, every.rivals)
    mine, safe = every.total[..., 0], every.level() < place
    guarantee = None
    for points in np.unique(mine)[::-1].tolist():
        if not safe[mine == points].all():
            break
        guarantee = points
    if safe.all():
        status = "clinched"
    elif (every.above() >= place).all():
        status = "eliminated"
    else:
        status = "open"
    return Claim(
        every.team, place, every.group, status, int(every.has[0]), every.left, guarantee,
        every.best, "points",
    )  # fmt: skip


def _settled(season, team: str, place: int, fixtures):
    """Which results of some games settle a place: the ways a game can go, and who is in and out."""
    fixtures = [season.fixture(id) for id in fixtures]
    if len(fixtures) > TOGETHER:
        raise ValueError(f"at most {TOGETHER} games at once")
    if len({f.id for f in fixtures}) < len(fixtures):
        raise ValueError("a game is named twice")
    for f in fixtures:
        if not f.remaining or f not in season.remaining:
            raise ValueError(f"{f.id} is not still to come")
    if _by_points(season):
        every = _Ways(season, team)
        _place(place, every.rivals)
        named = [every.at[f.id] for f in fixtures]
        others = tuple(n for n in range(len(every.at)) if n not in named)
        order = np.argsort(np.argsort(named)) if named else []
        safe, out = (
            np.moveaxis(x.all(others), order, range(len(named))) if named else x.all(others)
            for x in (every.level() < place, every.above() >= place)
        )
        return fixtures, every.ways, np.asarray(safe), np.asarray(out)
    ways = (1, -1)
    safe, out = (np.zeros((2,) * len(fixtures), bool) for _ in range(2))
    for at in product(range(2), repeat=len(fixtures)):
        ended = {
            f.id: replace(f, status="settled", result=Result(ways[k]), basis="hypothetical")
            for f, k in zip(fixtures, at, strict=True)
        }
        after = replace(season, fixtures=tuple(ended.get(f.id, f) for f in season.fixtures))
        status = certain(after, team, place).status
        safe[at], out[at] = status == "clinched", status == "eliminated"
    return fixtures, ways, safe, out


def _who(f, way: int) -> str | None:
    return {1: f.home, 0: None, -1: f.away}[way]


def combinations(season, team: str, place: int, fixtures) -> tuple[dict, ...]:
    """Every way some games can go, and whether a team is then certain of a place.

    For the results that would settle it tonight. ``status`` is as in
    ``certain``, after those results and before any other. A draw has
    None for its winner.
    """
    fixtures, ways, safe, out = _settled(season, team, place, fixtures)
    return tuple(
        {
            "winners": {f.id: _who(f, ways[k]) for f, k in zip(fixtures, at, strict=True)},
            "status": "clinched" if safe[at] else "eliminated" if out[at] else "open",
        }
        for at in product(range(len(ways)), repeat=len(fixtures))
    )


def guarantees(season, team: str, place: int, fixtures) -> tuple[dict, ...]:
    """Each smallest set of results, of some games, that together make a place certain.

    Smallest means that no result can be left out of one: without it the
    place would hang on something. The shortest sets come first. One with
    nothing in it says that the place is certain already, and none at all
    that no results of these games alone are enough. Each can be given to
    ``scenario(force=)``.
    """
    fixtures, ways, safe, _ = _settled(season, team, place, fixtures)
    # One more place on each axis, for a game that may go any way.
    for axis in range(len(fixtures)):
        safe = np.concatenate([safe, safe.all(axis, keepdims=True)], axis)
    least = safe.copy()
    for axis in range(len(fixtures)):
        # A result is needed only where the place is not certain without it.
        named = (slice(None),) * axis + (slice(0, len(ways)),)
        free = (slice(None),) * axis + (slice(len(ways), None),)
        least[named] &= ~safe[free]
    found = [
        {f.id: _who(f, ways[k]) for f, k in zip(fixtures, at, strict=True) if k < len(ways)}
        for at in np.argwhere(least).tolist()
    ]
    return tuple(sorted(found, key=len))


__all__ = ["Claim", "certain", "combinations", "guarantees"]
