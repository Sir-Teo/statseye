"""What the rules alone rule out, whoever is how good.

    from statseye.engine.season.fates import never

    never(future, champion(a) & champion(b))          # True: there is one champion
    never(future, champion(a) & ~reaches(a, final))   # True: it is won in the final

That no simulated season has something does not show that it cannot be. This does,
where it says so: it goes through every place a team can end in and every way on
from there through the bracket, for one team or for two at once, and something is
ruled out where none of them has it. Results so far are not looked at, so there are
more ways here than are left. ``False`` is therefore no proof of anything: only that
the table's places and the bracket do not rule it out by themselves.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import NamedTuple

import numpy as np

from .bracket import Bye, Entrant, Loser, Seed, Winner

MOST = 400_000
"""Ways for two teams together beyond which they are not gone through."""


class Fate(NamedTuple):
    """One way for one team: where it ends in the table or stands in the draw, the rounds it
    plays in, and the ties it wins and loses on the way."""

    start: object
    rounds: frozenset[str]
    won: frozenset[str]
    lost: frozenset[str]


def _onward(bracket, start) -> Iterator[Fate]:
    """Every way on from one place in the draw."""
    into = {}
    for tie in bracket.ties:
        for side, other in ((tie.a, tie.b), (tie.b, tie.a)):
            kind = type(side)
            key = (kind, side.tie) if kind in (Winner, Loser) else side
            into[key] = tie, isinstance(other, Bye)

    def on(key, rounds, won, lost):
        if key not in into:
            yield Fate(start, rounds, won, lost)
            return
        tie, free = into[key]
        rounds = rounds | {tie.round}
        yield from on((Winner, tie.key), rounds, won | {tie.key}, lost)
        if not free:  # With nobody on the other side it goes through.
            yield from on((Loser, tie.key), rounds, won, lost | {tie.key})

    none = frozenset()
    yield from on(start, none, none, none)


@lru_cache(maxsize=256)
def _fates(bracket, group: str | None, size: int, team: str) -> tuple[Fate, ...]:
    """Every way there is for a team of a group of some size: from each place it can end in, or
    from where it was put in the draw."""
    sides = [s for t in bracket.ties for s in (t.a, t.b)] if bracket is not None else []
    put = [s for s in sides if isinstance(s, Entrant) and s.team == team]
    starts = put or ([Seed(group, k) for k in range(1, size + 1)] if group is not None else [None])
    if bracket is None:
        none = frozenset()
        return tuple(Fate(s, none, none, none) for s in starts)
    return tuple(f for s in starts for f in _onward(bracket, s))


def _value(rules, bracket, fate: Fate, what: str) -> int | None:
    """What a column of the seasons holds of a team that goes this way, where that follows."""
    place = fate.start.place if isinstance(fate.start, Seed) else None
    if what == "seed":
        return place
    if what.startswith("place:"):
        return None if place is None else int(place in rules.places[what[6:]])
    if bracket is None:
        return None
    if what == "champion":
        return int(bracket.ties[-1].key in fate.won)
    return int(what[3:] in fate.rounds) if what.startswith("in:") else None


def never(future, event) -> bool:
    """Whether the table's places and the bracket leave no way for something to happen. Of things
    that rest on anything else, or on more than two teams, nothing is shown."""
    rules, bracket = future.competition, future.plan.bracket
    if any(key[0] != "team" for key in event.needs):
        return False
    teams = sorted({key[1] for key in event.needs})
    if not 1 <= len(teams) <= 2:
        return False
    known = {} if rules.ranking is None else rules.groups(rules.ranking.level)
    groups = {t: (g, len(ts)) for g, ts in known.items() for t in ts}
    if bracket is not None and any(isinstance(s, Seed) and s.group not in known
                                   for t in bracket.ties for s in (t.a, t.b)):  # fmt: skip
        return False  # It takes its sides from places that are not those of the table.
    ways = [_fates(bracket, *groups.get(t, (None, 0)), t) for t in teams]
    if len(teams) == 1:
        rows = [(f,) for f in ways[0]]
    elif len(ways[0]) * len(ways[1]) > MOST:
        return False
    else:  # No place is had by two, and no tie is won by both or lost by both.
        rows = [(f, g) for f in ways[0] for g in ways[1]
                if (f.start is None or f.start != g.start)
                and not f.won & g.won and not f.lost & g.lost]  # fmt: skip
    columns = {}
    for key in event.needs:
        k = teams.index(key[1])
        held = [_value(rules, bracket, row[k], key[2]) for row in rows]
        if None in held:
            return False
        columns[key] = np.array(held, int)
    return bool(rows) and not event.holds(columns).any()


__all__ = ["Fate", "never"]
