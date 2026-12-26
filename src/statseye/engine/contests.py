"""Any sport of two sides in the engine, from its past scores alone.

    from statseye.engine import Contests, Engine, Listed, Sport

    engine.register("handball", HANDBALL, [Contests(HANDBALL, games)])
    engine.event("handball", "g812").forecast("pregame").probability(home.wins() & (total > 55))

:mod:`statseye.adapt` finds the settings of the sport, :mod:`statseye.scores` how much is scored and
:mod:`statseye.exact` where scores land, so one table of every score answers for the winner, the margin, the
total and each side. It is the filter that was tested on held-out games of many sports, unchanged. A game is
forecast from what was out before it and nothing else, the settings included: they are found from the first
twenty results, again each time a quarter more are out and at the first released draw.
"""

from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .. import adapt, exact, scores
from .._refit import Refits
from ..core import canonical, digest, instant
from ..skill import Contest, apiece
from .adapters import AWAY, HOME, _allow, _index, _pick, final_rule, lawful, result_block
from .future import Block, Branch, EventKey, Future, Provenance, Unsupported
from .protocols import INTERFACE
from .query import RESULT
from .sports import Checkpoint, Sport

LEAST = 20
"""How many results must be out before anything is forecast."""


@dataclass(frozen=True)
class Listed:
    """One game, over or to come."""

    event: EventKey
    at: datetime
    """When it is forecast. Only results that were out by then are used."""
    home: str
    away: str
    score: tuple[int, int] | None = None
    """What each side scored, home first, or None if it is not known."""
    ready: datetime | None = None
    """When the score was out."""
    neutral: bool = False
    contest: Mapping[str, object] = field(default_factory=dict)
    """What else is known beforehand, by the names of ``statseye.skill.Contest``: ``people``, ``factors``,
    ``on``, ``long``, or ``home`` and ``away`` as named parts."""
    line: float | None = None
    """The closing margin expected for the home side. It is learned from afterwards only."""
    total_line: float | None = None
    measures: Mapping[str, float] | None = None
    """What else was counted in the game, home less away. It is learned from afterwards only."""
    did: Mapping[str, Mapping[str, float]] | None = None

    def __post_init__(self):
        object.__setattr__(self, "at", instant(self.at))
        if (self.score is None) != (self.ready is None):
            raise ValueError(f"{self.event}: a score goes with the time it was out")
        if self.home == self.away:
            raise ValueError(f"{self.event}: a side does not play itself")
        if self.score is not None:
            object.__setattr__(self, "ready", instant(self.ready))
            if self.ready <= self.at:
                raise ValueError(f"{self.event}: a score is out after the game was forecast")
            if len(self.score) != 2 or any(type(v) is not int or v < 0 for v in self.score):
                raise ValueError(f"{self.event}: a score is two whole numbers from nothing up")

    def asked(self) -> Contest:
        given = {"home": {f"team:{self.home}": 1.0}, "away": {f"team:{self.away}": 1.0},
                 "neutral": self.neutral, **self.contest}  # fmt: skip
        return Contest(str(self.event), self.at.timestamp(), self.event.season, **given)

    def played(self) -> scores.Scored:
        one, two = self.score
        game = adapt.Played(self.asked(), one - two, self.ready.timestamp(), self.line,
                            self.measures, self.did)  # fmt: skip
        return scores.Scored(game, one + two, self.total_line)


@dataclass(frozen=True)
class _Issued:
    listed: Listed
    told: object
    lands: object
    """Where scores land, or None where they cannot be read off a margin and a total."""
    learned: int
    settings: str
    digest: str
    joined: bool
    """Whether games that were out join the two sides, straight or through others."""


class _Met:
    """Who can be compared: all whom games join, straight or through others.

    A part that was on several sides, such as somebody who moved, joins them too.
    """

    def __init__(self, each: bool):
        self._each = each
        self._leads: dict[str, str] = {}

    def _lead(self, part: str) -> str:
        leads = self._leads
        while (above := leads.setdefault(part, part)) != part:
            leads[part] = part = leads[above]
        return part

    def _sides(self, contest: Contest) -> tuple[set[str], set[str]]:
        contest = apiece(contest) if self._each else contest
        return tuple({self._lead(p) for p in side} for side in (contest.home, contest.away))

    def learn(self, contest: Contest) -> None:
        home, away = self._sides(contest)
        self._leads.update(dict.fromkeys(home | away, min(home)))

    def joins(self, contest: Contest) -> bool:
        home, away = self._sides(contest)
        return not home.isdisjoint(away)


class Contests:
    """Forecasts of games to come, or gone by, in any sport of two sides that keeps score.

    ``home=False`` is for sports where nobody is at home. ``rules`` are the sport's event rules, if it
    has any, and leave only the final scores they allow. Where a contest is over once one side has won
    so many, as in volleyball or snooker, give ``statseye.engine.rules.FirstTo``.
    """

    interface = INTERFACE
    interventions = frozenset()
    name = "contests-v1"

    def __init__(self, sport: Sport, games: Iterable[Listed], *, home: bool = True, rules=None,
                 track: Mapping[str, Mapping] | None = None):  # fmt: skip
        self.sport, self.track = sport, dict(track or {})
        self.games = {}
        for g in games:
            if g.event.sport != sport.key:
                raise ValueError(f"{g.event} is not of {sport.key}")
            if g.event in self.games:
                raise ValueError(f"{g.event} is given twice")
            self.games[g.event] = g
        if len({(e.sport, e.competition) for e in self.games}) > 1:
            raise ValueError("give the games of one competition")
        self._ids = _index(self.games)
        if rules is not None and rules.sport.structure != sport.structure:
            raise ValueError(f"expected event rules for {sport.key} as these games are played")
        self._legal = final_rule(sport, rules)
        self._issued: dict[EventKey, _Issued] = {}
        self._replay(home)

    def _replay(self, home: bool) -> None:
        asked = sorted(self.games.values(), key=lambda g: (g.at, str(g.event)))
        done = sorted((g for g in asked if g.score), key=lambda g: (g.ready, str(g.event)))
        ready = [g.ready for g in done]
        model = lands = met = None
        name = settings = ""
        learned = joined = 0
        refits = Refits()
        for g in asked:
            out = bisect_right(ready, g.at)
            if out < LEAST:
                continue
            if refits.due(done, out, lambda d: d.score[0] == d.score[1]):
                past = [d.played() for d in done[:out]]
                model, lands, settings = _found(past, home)
                name = digest(canonical(settings))
                learned = out
                # Partners who change are parts of their own, where the settings say so.
                skill = model.winner if isinstance(model, scores.Scores) else model
                met, joined = _Met(skill.settings.each), 0
            for d in done[learned:out]:
                _learn(model, d.played())
            learned = out
            for d in done[joined:out]:
                met.learn(d.asked())
            joined = out
            told = model.forecast(g.asked())
            joins = met.joins(g.asked())
            self._issued[g.event] = _Issued(g, told, lands, out, name, digest(repr(told)), joins)

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint.pregame

    def events(self):
        return tuple(self._issued)

    def _one(self, event: EventKey | str, at: datetime | None = None) -> _Issued:
        few = f"{{}} is not among the games, or fewer than {LEAST} results were out before it"
        key = _pick(event, self._issued, self._ids, few)
        if key not in self._issued:
            raise Unsupported(few.format(key))
        found = self._issued[key]
        if at is not None and found.listed.at > instant(at):
            raise Unsupported(f"{key} is forecast at {found.listed.at}, which is later")
        return found

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime:
        return self._one(event, at).listed.at

    def outcome(self, event: EventKey | str, at: datetime | None = None) -> dict | None:
        g = self._one(event, at).listed
        if g.score is None or (at is not None and g.ready > instant(at)):
            return None
        one, two = g.score
        return {HOME: one, AWAY: two, RESULT: int(np.sign(one - two))}

    def expects(self, event: EventKey | str, at: datetime | None = None) -> tuple[float, float]:
        """What each side was expected to score, home first, without the table of every score."""
        told = self._one(event, at).told
        if not isinstance(told, scores.Told):
            raise Unsupported("these games tell who won and not what was scored")
        return tuple(max(0.0, x) for x in told.score)

    def forecast(self, event, *, checkpoint, known=None, state=None, scenario=None, at=None):
        _allow(self, scenario)
        if not checkpoint.pregame:
            raise Unsupported(f"{self.name} forecasts before a game only")
        issued = self._one(event, at)
        g, told = issued.listed, issued.told
        winner = told.winner if isinstance(told, scores.Told) else told
        absent, estimates = {}, {}
        assumptions = [
            "each side has one strength, and no style that suits it against some more than others",
            "what is not known of the strengths is told too small by the filter, though who wins is "
            "told about as surely as it should be (see statseye.doubt)",
        ]
        if not issued.joined:
            assumptions.append(
                "no game that was out joins the two sides, not even through others, so how they "
                "compare is not known: both are taken to come from equal company, and the doubt "
                "about that is not told"
            )
        if issued.lands is not None:
            table = issued.lands.of(told)
            some = table.chances > 0
            one, two, mass = table.home[some], table.away[some], table.chances[some]
            block = Block({HOME: one, AWAY: two, RESULT: np.sign(one - two)}, mass / mass.sum(),
                          f"{self.name} score")  # fmt: skip
            if not self.sport.clock and getattr(self._legal, "valid_final", None) is None:
                assumptions.append("nobody said which final scores this sport allows, so some that "
                                   "cannot happen have a chance too. Where one side has to win so "
                                   "many, pass rules=FirstTo(sport, so many)")  # fmt: skip
        else:
            chances = winner.chances
            signs = (-1, 0, 1) if len(chances) == 3 else (-1, 1)
            block = result_block(dict(zip(signs, chances, strict=True)), f"{self.name} result")
            reason = "Scores of these games do not tell where a score lands."
            absent = {HOME: reason, AWAY: reason}
            if isinstance(told, scores.Told):
                estimates = {HOME: told.score[0], AWAY: told.score[1]}
        provenance = Provenance(
            sport=g.event.sport, competition=g.event.competition, season=g.event.season,
            event_id=g.event.event_id, home=g.home, away=g.away, as_of=g.at, checkpoint="pregame",
            horizon="final", adapter=self.name, models=((self.name, issued.digest),),
            references={"released_results": issued.learned, "settings": issued.settings},
            assumptions=tuple(assumptions), inputs={"neutral": g.neutral},
        )  # fmt: skip
        future = Future([Branch(1.0, (block,), estimates)], provenance, absent=absent, raw=told,
                        track=self.track, explanation={"margin": dict(winner.why())})  # fmt: skip
        return lawful(future, self._legal)


def _found(past: list[scores.Scored], home: bool):
    """The model that past games find, where scores land, and what was found, as plain data."""
    if len({d.total for d in past}) < 2:  # Only who won, or by how much, is told.
        found = adapt.fit([d.game for d in past], home=home)
        return found.model(), None, found.settings.to_dict()
    found = scores.fit(past, home=home)
    try:
        lands = exact.learn(found)
    except ValueError:
        lands = None
    return found.model(), lands, {"winner": found.winner.settings.to_dict(),
                                  "total": found.sport.settings.to_dict()}  # fmt: skip


def _learn(model, done: scores.Scored) -> None:
    if isinstance(model, scores.Scores):
        model.learn(done)
    else:
        g = done.game
        model.learn(g.contest, g.margin, g.line, g.measures, g.did)


__all__ = ["LEAST", "Contests", "Listed"]
