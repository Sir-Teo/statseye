"""Bring a simulated season up to date by playing again only what the news changed.

Every random number has an address: the seed, the game, the purpose and
the draw. So a game whose chances are as they were comes out as it did,
and a season in which no result moved ends as it did. ``refresh`` finds
the seasons in which something did move and plays only those again. By
how much a game is won counts only where a margin parted two teams.

The answer is the one a new simulation would give, bit for bit, and has
the same ID. This is a way to have it sooner and never an approximation.
Where it cannot be sure of that it plays everything again and says why.
"""

from typing import NamedTuple

import numpy as np

from ..future import Unsupported
from .providers import Law
from .ranking import Table
from .simulate import Plan, _Run, check, finish, merge


class Reuse(NamedTuple):
    """What of an earlier simulation could be kept."""

    seasons: int
    """Seasons played again."""
    draws: int
    games: int
    """Games left whose chances are not what they were, or that are over now."""
    why: str = ""
    """Why every season was played again, where that was so."""

    @property
    def kept(self) -> float:
        """The share of seasons that stand as they were."""
        return 1 - self.seasons / self.draws


class _Some(_Run):
    """Some draws of one batch, each with the random numbers it would have in the whole."""

    def __init__(self, plan: Plan, start: int, count: int, index: np.ndarray):
        super().__init__(plan, start, count, False)
        self.index, self.rows = index, len(index)

    def uniform(self, slot, purpose):
        return super().uniform(slot, purpose)[self.index]

    def normal(self, slot, purpose):
        return super().normal(slot, purpose)[self.index]


def refresh(earlier, season, *, provider=None, live=None, play=(), partial=False):
    """A later reading of a season, simulated from what an earlier simulation already holds.

    Takes what ``Season.simulate`` takes but for the seed and the draws,
    which are those of ``earlier``. Returns the new ``SeasonFuture`` and
    a ``Reuse``.
    """
    from .outlook import SeasonFuture

    if earlier.exact or earlier.conditions:
        raise Unsupported("only a whole sample can be brought up to date")
    old, draws, batch = earlier.plan, earlier.draws, earlier._batch
    provider = provider or season.provider or old.provider
    laws = {id: Law.of(value) for id, value in (live or {}).items()}
    new = Plan(season, provider, old.seed, laws, tuple(play), partial)
    new.warm()
    old.warm()
    why = _unlike(old, new)
    if why:
        future = SeasonFuture.made(
            new, draws, exact=False, batch=batch, workers=earlier._workers
        )  # fmt: skip
        return future, Reuse(draws, draws, len(new.games), why)
    was, now = ({f.id: k for k, f in enumerate(p.games)} for p in (old, new))
    over = [id for id in was if id not in now]
    moved = [id for id in now if _chances(old, was[id]) != _chances(new, now[id])]
    again, parts = 0, []
    for at in range(0, draws, batch):
        part, n = _part(earlier, new, at, min(batch, draws - at), was, now, over, moved)
        parts.append(part)
        again += n
    held = merge(parts)
    held["seen"] = earlier._held["seen"] | held["seen"]
    check(new, held)
    future = SeasonFuture(new, held, draws=draws, batch=batch, workers=earlier._workers)
    return future, Reuse(again, draws, len(over) + len(moved))


def _chances(plan: Plan, k: int):
    """Everything a game's outcome hangs on but its random number."""
    law, put = plan.laws[k], plan.forced.get(plan.games[k].id)
    drawn = not isinstance(law, Law)
    return (
        float(law) if drawn else law.to_dict(),
        None if put is None else put.to_dict(),
        # How much is scored hangs on the day too.
        plan.games[k].starts if drawn and plan.goals else None,
    )


def _unlike(old: Plan, new: Plan) -> str:
    """Why nothing of one plan can be used for the other, or an empty string."""
    one, two = old.season.competition, new.season.competition
    if one.id != two.id:
        return "the rules or the teams are not the same"
    if old.drawn != new.drawn or (old.drawn and old.provider.to_dict() != new.provider.to_dict()):
        return "each team's strength is drawn another way"
    if new.pace and old.turns != new.turns:
        return (
            "strengths move from game to game, and the games left are not the same or not in the "
            "order they were"
        )
    if old.season.given != new.season.given:
        return "points were taken away or given"
    if (old.scores, old.goals) != (new.scores, new.goals):
        return "margins or scores are known of other games"
    if old.out != new.out or old.played != new.played:
        return "the bracket itself has moved on"
    for tie in new.bracket.ties if new.bracket else ():
        for neutral in {host == "N" for host in tie.hosts}:
            pair = (p.chances(tie.stage, neutral) for p in (old, new))
            if not np.array_equal(*pair, equal_nan=True):
                return "the chances of later rounds are not the same"
    was, now = ({f.id: f for f in p.games} for p in (old, new))
    if not now.keys() <= was.keys():
        return "there are games to play that were not there before"
    if any(now[id].sides != was[id].sides for id in now):
        return "a game has other sides"
    later = {f.id: f for f in new.season.fixtures}
    over = [later.get(id) for id in was.keys() - now.keys()]
    if any(f is None or f.result is None or f.sides != was[f.id].sides for f in over):
        return "a game that was to come is no longer played"
    # The settled games must be those there were and the ones now over, and nothing else.
    add = Table.of(two, over)
    used = [True, True, new.scores, new.goals, new.goals]
    parts = zip(
        old.base, (add.wins, add.draws, add.margin, add.scored, add.away), new.base, used,
        strict=True,
    )  # fmt: skip
    if any(need and not np.array_equal(a + b, c) for a, b, c, need in parts):
        return "a result counted before has been corrected"
    return ""


def _part(earlier, new: Plan, at: int, count: int, was: dict, now: dict, over, moved):
    """One batch: the seasons in which a result moved played again, and the rest as they were."""
    old, rows = earlier.plan, slice(at, at + count)
    before, after = _Run(old, at, count, False), _Run(new, at, count, False)
    held = {
        name: value[rows].copy()
        for name, value in earlier._held.items()
        if isinstance(value, np.ndarray) and name != "outcome"
    }
    # A margin or a score matters only where the places were settled by one.
    fine = held.get("fine", np.zeros(count, bool))
    changed, fresh = np.zeros(count, bool), {}
    for id in (*moved, *over):
        if id in now:
            told = after.game(now[id])
            fresh[now[id]] = told[0]
        else:
            result = new.season.fixture(id).result
            told = result.winner, result.margin, result.home
        winner, gap, goals = before.game(was[id])
        changed |= winner != told[0]
        if gap is not None:
            changed |= fine & (gap != told[1])
            shift = np.subtract(told[1], gap, dtype=np.int32)
            for side, way in zip(old.games[was[id]].sides, (1, -1), strict=True):
                held["margin"][:, new.at[side]] += way * shift
        if goals is not None:
            changed |= fine & (goals != told[2])
    index = np.flatnonzero(changed)
    held["outcome"] = _outcomes(earlier, new, rows, was, now, fresh)
    held["weight"], held["seen"] = None, set()
    if len(index):
        some = finish(_Some(new, at, count, index))
        for name, value in some.items():
            if isinstance(value, np.ndarray) and name != "outcome":
                held[name][index] = value
        held["seen"] = some["seen"]
    return held, len(index)


def _outcomes(earlier, new: Plan, rows: slice, was: dict, now: dict, fresh: dict) -> np.ndarray:
    """Who won each game still to come, as ``simulate.finish`` keeps it."""
    draws = new.season.competition.draws
    held = earlier._held["outcome"][rows]
    if not draws:
        held = np.unpackbits(held, axis=1, count=len(was))
    found = held[:, [was[id] for id in now]]
    for k, winner in fresh.items():
        found[:, k] = winner if draws else winner > 0
    return found if draws else np.packbits(found, axis=1)


__all__ = ["Reuse", "refresh"]
