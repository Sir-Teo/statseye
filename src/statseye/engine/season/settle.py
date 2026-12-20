"""Whether something has come about, by the results and the rules alone.

    from statseye.engine.season.settle import came_about, standing

    came_about(season, "1610612744", "reaches first_round")     # "yes", "no" or "open"
    came_about(season, "brinmouth", "relegated")
    standing({"team": "corran", "games": [...], "least": 2}, season)

A forecast that gives something no chance does not show that it cannot be: no
simulated season may have had it. So nothing here is read from a forecast. A
place in the table counts as taken once every way the games left can go gives
it (see ``proof``), or once the table is done. A round counts as reached once
the ties on the way there have been won, game by game, and as missed once no way
there is left.

What is said before every way is closed is sound but may come late. A tie-break
is looked at only when all games are played, so a place that only a tie-break
would give is open until then.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import timedelta
from typing import NamedTuple

from ...core import stamp
from ..future import Unsupported
from .bracket import Bye, Entrant, Loser, Seed, Winner
from .proof import certain

YES, NO, OPEN = "yes", "no", "open"
LINE = re.compile(r"(wins|place) ([1-9][0-9]{0,2})")
"""A thing with a number in it: that many games won or more, or that place in the table or better."""


# Games.


def ahead(season, team: str, days: float | None = None) -> list:
    """A team's games to come, the next first."""
    last = None if days is None else season.cutoff + timedelta(days=days)
    held = [f for f in season.fixtures if team in f.sides and f.remaining and f.starts is not None
            and f.starts > season.cutoff and (last is None or f.starts <= last)]  # fmt: skip
    return sorted(held, key=lambda f: (f.starts, f.id))


def listed(season, id: str):
    """A game by any name it has been listed under, or None.

    A game is called what the first source that lists it calls it. So it has
    another name once a source that comes before has it too, and is the same game.
    """
    if (f := season._by_id.get(id)) is not None:
        return f
    found = [f for f in season.fixtures if any(own == id for _, own in f.listed)]
    return found[0] if len(found) == 1 else None


def standing(check: Mapping, season) -> str:
    """Whether what a check is of has come about: yes, no, or open."""
    return _standing(check, {id: listed(season, id) for id in check["games"]})


def _standing(check: Mapping, games: Mapping) -> str:
    won, left = 0, 0
    for f in games.values():
        if f is None or f.remaining:
            left += 1
        elif f.result is not None:
            won += f.result.winner == (1 if f.home == check["team"] else -1)
    return "yes" if won >= check["least"] else "no" if won + left < check["least"] else "open"


def settled(check: Mapping, records, then, now) -> str | None:
    """When a check was settled as it stands now, by the results as they were told."""
    if standing(check, now) == "open":
        return None
    words = [(w.at, id, w.fixture) for id in check["games"] if (f := listed(now, id))
             for w in records.results(then, now, only=f.id)]  # fmt: skip
    games = {id: listed(then, id) for id in check["games"]}
    since, was = None, _standing(check, games)
    for at, id, f in sorted(words, key=lambda w: w[:2]):
        games[id] = f
        is_ = _standing(check, games)
        if is_ != was:
            since, was = at, is_
    return since and stamp(since)


# The table and the bracket.


class _May(NamedTuple):
    """Whether a team may still be somewhere, and whether it is sure to be."""

    may: bool
    sure: bool


def places(season, team: str) -> tuple[int, int]:
    """The best and the worst place a team can still finish in, in its own group."""
    rules = season.competition
    if rules.ranking is None:
        raise Unsupported(rules.capabilities()["ranking"]["why"])
    team = rules.team(team).id
    held = season.__dict__.setdefault("_settled_places", {})  # A season never changes.
    if team not in held:
        held[team] = _places(season, rules, team)
    return held[team]


def _places(season, rules, team: str) -> tuple[int, int]:
    members = next(m for m in rules.groups(rules.ranking.level).values() if team in m)
    if not season.remaining and not season.audit().short:
        at = 1
        for held in next(
            o for o in season.standings().orders.values() if any(team in p for p in o)
        ):
            if team in held:
                return at, at + len(held) - 1
            at += len(held)
    best, worst = 1, len(members)
    if season.audit().short:
        return best, worst  # Games are owed that nobody lists, so not every way is known.
    try:
        certain(season, team, 1)
    except Unsupported:
        return _by_count(season, team, members)
    for k in range(1, len(members)):
        status = certain(season, team, k).status
        if status == "eliminated":
            best = k + 1
        elif status == "clinched":
            worst = k
            break
    return best, worst


def _by_count(season, team: str, members) -> tuple[int, int]:
    """The same by what each could still get and lose alone, where there are too many ways to
    look at every one. It leaves more open than there is, and never less."""
    rules, rows = season.competition, season.table()
    if rules.points is None:
        return 1, len(members)
    left = {t: sum(t in f.sides for f in season.remaining) for t in members}
    least = {t: rows[t].points(rules.points) + min(rules.points) * left[t] for t in members}
    most = {t: rows[t].points(rules.points) + max(rules.points) * left[t] for t in members}
    above = sum(least[t] > most[team] for t in members if t != team)
    below = sum(most[t] < least[team] for t in members if t != team)
    return 1 + above, len(members) - below


def came_about(season, team: str, what: str) -> str:
    """Whether a team has done one of the things ``questions`` lists, or one with a number in it
    (``LINE``): yes, no, or open yet."""
    rules = season.competition
    team = rules.team(team).id
    if found := LINE.fullmatch(what):
        return _line(season, team, found[1], int(found[2]))
    if what in rules.places and not (what == "champion" and rules.bracket is not None):
        best, worst = places(season, team)
        within = [p in rules.places[what] for p in range(best, worst + 1)]
        return YES if all(within) else OPEN if any(within) else NO
    if rules.bracket is None:
        raise Unsupported(rules.capabilities()["postseason"]["why"])
    rounds = rules.bracket.rounds
    if what != "champion" and what.removeprefix("reaches ") not in rounds:
        raise KeyError(f"{what!r} is nothing a team here can do")
    ties = _walk(season, team)
    if what == "champion":
        final = next(t.key for t in rules.bracket.ties if t.round == rounds[-1])
        found = ties[final][1]
    else:
        held = [ties[t.key][0] for t in rules.bracket.ties if t.round == what[8:]]
        found = _May(any(h.may for h in held), any(h.sure for h in held))
    return YES if found.sure else OPEN if found.may else NO


def _line(season, team: str, what: str, n: int) -> str:
    rules = season.competition
    if rules.ranking is None:
        raise Unsupported(rules.capabilities()["ranking"]["why"])
    if what == "place":
        best, worst = places(season, team)
        return YES if worst <= n else NO if best > n else OPEN
    won = season.table()[team].won
    # Games it is owed that nobody lists yet can still be won.
    left = sum(team in f.sides for f in season.remaining) + season.audit().short.get(team, 0)
    return YES if won >= n else NO if won + left < n else OPEN


def _walk(season, team: str) -> dict[str, tuple[_May, _May]]:
    """For every tie: whether a team is in it, and whether it wins it."""
    rules = season.competition
    group, best, worst = None, 1, 1
    if any(isinstance(s, Seed) for t in rules.bracket.ties for s in (t.a, t.b)):
        group = next(g for g, m in rules.groups(rules.ranking.level).items() if team in m)
        best, worst = places(season, team)
    # A knockout brings two teams together once, so who it has met at a stage, the first
    # to begin with, are its ties there one after another.
    met: dict[str, list[list]] = {}
    for stage in {t.stage for t in rules.bracket.ties}:
        by: dict[str, list] = {}
        games = [f for f in season.after(stage) if team in f.sides and f.status == "settled"]
        for f in sorted(games, key=lambda f: (f.starts is None, f.starts, f.id)):
            by.setdefault(f.away if f.home == team else f.home, []).append(f)
        met[stage] = list(by.values())
    # Where a result was changed, they may have met somebody they would not have. Then only a tie
    # whose two sides are both known counts as the one that was played.
    who = _sides(season) if any(c["change"] == "rewrite" for c in season.changes) else None
    found: dict[str, tuple[_May, _May]] = {}
    lost: dict[str, _May] = {}

    def side(s) -> _May:
        if isinstance(s, Entrant):
            return _May(s.team == team, s.team == team)
        if isinstance(s, Seed):
            here = s.group == group
            return _May(here and best <= s.place <= worst, here and best == s.place == worst)
        if isinstance(s, Winner):
            return found[s.tie][1]
        return lost[s.tie] if isinstance(s, Loser) else _May(False, False)

    for tie in rules.bracket.ties:
        a, b = side(tie.a), side(tie.b)
        in_ = _May(a.may or b.may, a.sure or b.sure)
        won, out = _May(in_.may, False), _May(in_.may, False)
        if in_.sure and (isinstance(tie.a, Bye) or isinstance(tie.b, Bye)):
            won, out = _May(True, True), _May(False, False)
        elif in_.sure and (games := _met(season, tie, who[tie.key]) if who is not None
                           else met[tie.stage] and met[tie.stage].pop(0)):  # fmt: skip
            wins = sum((f.result.winner > 0) == (f.home == team) for f in games)
            if wins >= tie.needed:
                won, out = _May(True, True), _May(False, False)
            elif len(games) - wins >= tie.needed:
                won, out = _May(False, False), _May(True, True)
        found[tie.key], lost[tie.key] = (in_, won), out
    return found


def _met(season, tie, sides: tuple) -> list:
    """The games two teams played in a tie. None while either of them is not known."""
    return [] if None in sides else [f for f in season.after(tie.stage)
                                     if f.status == "settled" and set(f.sides) == set(sides)]  # fmt: skip


def _sides(season) -> dict[str, tuple[str | None, str | None]]:
    """Who is in each tie, as far as the table is done and the ties before it were played."""
    rules, seeds = season.competition, {}
    if not season.remaining and not season.audit().short and rules.ranking is not None:
        for group, order in season.standings().orders.items():
            at = 1
            for held in order:
                if len(held) == 1:
                    seeds[group, at] = held[0]
                at += len(held)
    found: dict[str, tuple] = {}
    ends: dict[str, tuple] = {}

    def side(s):
        if isinstance(s, Entrant):
            return s.team
        if isinstance(s, Seed):
            return seeds.get((s.group, s.place))
        return ends[s.tie][isinstance(s, Loser)] if isinstance(s, (Winner, Loser)) else None

    for tie in rules.bracket.ties:
        a, b = found[tie.key] = side(tie.a), side(tie.b)
        ends[tie.key] = None, None
        if isinstance(tie.a, Bye) or isinstance(tie.b, Bye):
            ends[tie.key] = b if isinstance(tie.a, Bye) else a, None
        elif games := _met(season, tie, (a, b)):
            wins = sum((f.result.winner > 0) == (f.home == a) for f in games)
            if max(wins, len(games) - wins) >= tie.needed:
                ends[tie.key] = (a, b) if wins >= tie.needed else (b, a)
    return found


__all__ = [
    "LINE",
    "NO",
    "OPEN",
    "YES",
    "ahead",
    "came_about",
    "listed",
    "places",
    "settled",
    "standing",
]
