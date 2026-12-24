"""Every horizon of a competition from one place, and every answer from one future.

    from statseye.engine.season.horizons import future

    f = future(app, sport="basketball", competition="nba", draws=20_000)
    f.horizons()                          # what can be asked, and why not where it cannot
    f.day("2026-12-18")                   # each game of a day: its chances and its margin
    f.week()                              # each team over the next seven days
    f.streak("DEN", 5)                    # it loses each of its next five games
    f.team("DEN").wins                    # how many games it wins, as a quantity
    f.probability(f.wins("401910140", "DEN") & f.team("DEN").makes_playoffs)
    f.given(f.wins("401910140", "DEN")).standings()
    f.ask("chance of champion(DEN) if 401910140 = DEN")
    f.next("401910132")                   # what may come next in a game under way
    f.players("401910140")                # its frozen player forecast, where one was given
    f.table()                             # each team's final record and places, and what is proved
    f.postseason()                        # each round: who reaches it, meets whom, and how
    f.together()                          # whether all of it holds together as one world
    f.takes("playoffs(DEN)", back=1)      # what would bring a chance back to a day before

A ``Forecast`` is one ``Selection`` of an ``Application``: a competition,
what was known by a cutoff, what was put in, a number of draws and a
seed. Every answer about a day, a week, the season or the postseason is
read from the same simulated seasons, the ones every view of that
selection shows. A game that one simulated season has the home side
win is won by it in that season's table and bracket too, so a question
that joins horizons is answered jointly, not by multiplying chances.

What cannot be answered says why. Nothing here is graded against what
happened, and nothing here learns anything.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from math import fsum
from zoneinfo import ZoneInfo

import numpy as np

from ...core import stamp
from ..future import EventKey, Unsupported
from ..grammar import SIMULATED, Action, current
from ..query import Event, Quantity
from ..trajectory import _checked, prospects
from .application import Application, Selection
from .competition import REGULAR
from .timeline import _plays

SUPPORTED, CONDITIONAL, UNAVAILABLE = "supported", "conditional", "unavailable"
STATUSES = (SUPPORTED, CONDITIONAL, UNAVAILABLE)
WEEK = 7
INTERVAL = 0.8
"""How much of a game's margins the range around its middle holds."""


@dataclass(frozen=True)
class Horizon:
    """How far ahead a question looks, whether it can be answered here, and from what."""

    key: str
    asks: str
    """What is predicted at this horizon."""
    status: str
    how: str
    """Where it is answered, or would be."""
    rests: str
    """What the answer rests on. Where there is none, why."""

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"a horizon is {', '.join(STATUSES)}")

    def to_dict(self) -> dict:
        return {"key": self.key, "asks": self.asks, "status": self.status, "how": self.how,
                "rests": self.rests}  # fmt: skip


def future(app: Application, selection: Selection | Mapping | None = None, **asked) -> "Forecast":
    """The forecast of one selection, given whole or by as much of one as ``Application.select``
    takes: sport, competition, date, cutoff, scenario, turned, draws and seed."""
    if not isinstance(selection, Selection):
        selection = app.select({**(selection or {}), **asked})
    elif asked:
        raise ValueError("give a selection, or what to select, not both")
    return Forecast(app, selection)


class Forecast:
    """Every horizon of one selection."""

    def __init__(self, app: Application, selection: Selection):
        self.app, self.selection = app, selection
        self.place = app.place(selection)
        self.world = app.world(selection)

    @property
    def id(self) -> str:
        """The selection's, which every view of it shares."""
        return self.selection.id

    @property
    def season(self):
        """What was known at the cutoff, with what was put in."""
        return self.future.season

    @property
    def future(self):
        """The simulated seasons. Raises where none could be made, or what was put in clashes."""
        return self.world.future

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.world.season.competition.zone)

    # What can be asked.

    def horizons(self) -> list[Horizon]:
        """Each horizon, from the next action to several seasons, as it stands for this place."""
        world = self.world
        provider = world.before.plan.provider if world.before is not None else None
        name = provider.name if provider is not None else "nobody"
        chances = f"the chances {name} gives each game, which are not graded here"
        refused = world.refused or world.clash
        rules = world.season.competition
        # What one game still to come is told by: its winner, its margin, its score.
        law = self._some_law()
        told = "winner" if law is None or law.margin is None else "winner and margin"
        told += "" if law is None or law.home is None else ", and each side's score"
        found = [
            Horizon(
                "action", "what comes next in a game under way, and the chance after each",
                CONDITIONAL if hasattr(provider, "policy") else UNAVAILABLE, "Forecast.next(game)",
                f"how {name} plays any game on from where it stands, for each side, not "
                "learned from the game itself" if hasattr(provider, "policy")
                else f"{name} does not say how a game is played on from where it stands",
            ),
            Horizon(
                "period", "a period's score, the lead at halftime", UNAVAILABLE, "",
                "a game's law here is of how it ends; no period is told apart in it",
            ),
            Horizon(
                "game", "who wins a game, and by how much", SUPPORTED, "Forecast.day(date)",
                f"{chances}: the {told}"
                + ("" if law is not None and law.home is not None
                   else ". Totals and exact scores are not in them"),
            ),
            self._player(),
            Horizon("day", "every game of a day", SUPPORTED, "Forecast.day(date)", chances),
            Horizon(
                "week", "each team's games over the next days: wins, sweeps and runs", SUPPORTED,
                "Forecast.week(start, days), Forecast.streak(team, games)",
                f"the simulated seasons, played by {chances}",
            ),
            Horizon(
                "season", "wins, places, seeds and the table at the end", SUPPORTED,
                "Forecast.table(), Forecast.team(team), Forecast.ask(question)",
                f"the simulated seasons, played by the competition's own rules and {chances}. "
                "What is proved is worked out from every way the games left can go, with no "
                "chance in it",
            ),
            Horizon(
                "postseason", "who reaches each round, meets whom, and wins the title",
                SUPPORTED if rules.bracket is not None else UNAVAILABLE,
                "Forecast.postseason(), Forecast.team(team).champion",
                f"the simulated seasons, played on through the bracket by {chances}. A listed "
                "game of a later round is counted where its pair meets and their tie is not "
                "over before it; one not yet listed counts only as part of its tie"
                if rules.bracket is not None else "this competition has no knockout rounds",
            ),
            Horizon(
                "honours", "awards and leaders: who scores most, who is named best",
                UNAVAILABLE, "", "no player is played in these seasons, so nothing of a "
                "player's can be counted to the end of one",
            ),
            Horizon(
                "seasons", "several seasons ahead", UNAVAILABLE, "",
                "a simulation ends with this season; nothing carries a roster or a strength "
                "into the next",
            ),
            Horizon(
                "what if", "a result put in, a game moved or called off, a team withdrawn, a "
                "player out, a possession that went another way", CONDITIONAL,
                "Selection.scenario, Selection.turned, Forecast.ask(... if ...)",
                "what was put in changes only what it names; everything else is played as "
                f"before, by {chances}. A player out changes a game only as {name} counts an "
                "absence",
            ),
        ]  # fmt: skip
        if refused:
            # The horizons that rest on the seasons have nothing to rest on.
            seasons = {"action", "game", "day", "week", "season", "postseason", "what if"}
            found = [
                Horizon(h.key, h.asks, UNAVAILABLE, h.how, f"no season was simulated: {refused}")
                if h.key in seasons else h
                for h in found
            ]  # fmt: skip
        return found

    def _player(self) -> Horizon:
        frozen = self.app.frozen.get(self.place.key)
        asks = "a player's minutes, points and the rest, ahead"
        if frozen is None:
            return Horizon(
                "player", asks, UNAVAILABLE, "views.player, as on record",
                "no player is projected: none is played in these seasons, and no frozen "
                "per-game player forecasts were given for this competition",
            )  # fmt: skip
        return Horizon(
            "player", asks, CONDITIONAL, "Forecast.players(game), the edition's players",
            f"the forecasts the frozen {frozen.model} model made of each game before its start, "
            "shown once issued and apart from the seasons: no player is played in them, and "
            "the model's own game chance is not theirs",
        )  # fmt: skip

    def players(self, game: str) -> dict:
        """One game's frozen player forecast, as known at the cutoff, and what it leaves out."""
        frozen = self.app.frozen.get(self.place.key)
        if frozen is None:
            raise Unsupported("no frozen player forecasts were given for this competition")
        return frozen.game(self.world.season.fixture(game), self.selection.cutoff, self._book())

    def _book(self):
        """The players on record by the cutoff, or None where there is no such record."""
        s, world = self.selection, self.world
        try:
            return self.app._once(("book", self.place.key, s.cutoff),
                                  lambda: self.place.book(world.season))  # fmt: skip
        except Unsupported:
            return None

    def _some_law(self):
        """The law of a game still to come, or None where there is none."""
        if self.world.before is None:
            return None
        plan = self.world.before.plan
        for f in plan.games:
            try:
                return plan.ends(f.id)
            except Unsupported:
                continue
        return None

    # A day.

    def day(self, day: date | str | None = None) -> list[dict]:
        """Every game that starts on a day, by the competition's clock, and how it may end.

        ``chance`` is what every view takes a game's chance from. ``seasons``
        is the share of simulated seasons in which the home side wins it,
        with its sampling error. They differ by that error only, but for a
        game of a series that may not be needed, where strengths are drawn
        anew for each season. ``seasons`` counts only the seasons in which it
        is played, and that a series goes so far is news of its two sides.
        ``chance`` is None where the provider draws strengths and gives no
        law over all of them.
        """
        day = self._day(day)
        season, plan = self.season, self.future.plan
        games = [f for f in season.fixtures if f.starts and None not in f.sides
                 and f.starts.astimezone(self.zone).date() == day]  # fmt: skip
        return [self._game(f, plan) for f in sorted(games, key=lambda f: (f.starts, f.id))]

    def _day(self, day) -> date:
        if day is None:
            return self.selection.date
        return date.fromisoformat(day) if isinstance(day, str) else day

    def _game(self, f, plan) -> dict:
        from .views import _odds

        body = {"id": f.id, "starts": stamp(f.starts), "home": f.home, "away": f.away,
                "stage": f.stage, "status": f.status, "result": None,
                "put": self.selection.scenario.force.get(f.id), "chance": None,
                "seasons": None, "margin": None, "score": None, "why": None}  # fmt: skip
        if f.result is not None:
            body["result"] = {"winner": f.result.winner, "home": f.result.home,
                              "away": f.result.away}  # fmt: skip
        body["chance"] = _odds(plan, f)
        if f.status in ("settled", "canceled"):
            return body
        try:
            law = plan.ends(f.id)
        except Unsupported as why:
            return body | {"why": str(why)}
        if law.margin is not None:
            body["margin"] = _spread(law.margin, law.chance)
        if law.home is not None:
            body["score"] = {"home": _spread(law.home, law.chance),
                             "away": _spread(law.away, law.chance),
                             "total": _spread(law.home + law.away, law.chance)}  # fmt: skip
        body["seasons"] = self._seasons(f.id, f.home)
        return body

    def _seasons(self, game: str, home: str) -> dict | None:
        """How often a game is played in the seasons, and how often the home side wins it then.

        A game of the table is always played. One of a later round is
        played where its pair meets and their tie is not over before it.
        """
        future = self.future
        if game not in future._place and game not in future._knocked:
            return None
        plays = future.estimate(future.plays_fixture(game))
        if plays.probability == 0:
            return {"plays": 0.0, "home": None, "error": None}
        won = future.given(future.plays_fixture(game)).estimate(self.wins(game, home))
        return {"plays": plays.probability, "home": won.probability, "error": won.standard_error}

    # Several days.

    def week(self, start: date | str | None = None, days: int = WEEK) -> list[dict]:
        """Each team over some days from a day, the selection's own by default.

        Games already over count as they went. Those to come are counted in
        each simulated season: ``wins`` is how many it wins, ``all`` the
        chance that it wins every one of them that is played, and ``none``
        that it wins none. A game of a later round that may not be played
        is in ``contingent``, and counts only where it is. A game the
        seasons do not play is in ``apart``, with ``why``, and in no count.
        """
        if type(days) is not int or not 1 <= days <= 366:
            raise ValueError("days is a whole number from 1 to 366")
        first = self._day(start)
        last = first + timedelta(days=days - 1)
        season, future = self.season, self.future
        found = []
        for team in season.competition.ids:
            games = sorted((f for f in season.fixtures if team in f.sides and f.starts
                            and f.status != "canceled"
                            and first <= f.starts.astimezone(self.zone).date() <= last),
                           key=lambda f: (f.starts, f.id))  # fmt: skip
            if not games:
                continue
            won = sum(1 for f in games if f.result is not None and _won(f, team) == 1)
            ahead = [f for f in games if f.result is None and self._played(f.id)]
            apart = [f.id for f in games if f.result is None and not self._played(f.id)]
            row = {"team": team, "ids": [f.id for f in games], "games": len(games),
                   "over": sum(f.result is not None for f in games), "won": won,
                   "contingent": [], "apart": apart,
                   "why": _apart(apart, future) if apart else None,
                   "wins": None, "all": None, "none": None}  # fmt: skip
            if ahead:
                plays = {f.id: future.estimate(future.plays_fixture(f.id)).probability
                         for f in ahead}  # fmt: skip
                row["contingent"] = [id for id, p in plays.items() if p < 1]
                wins = self._wins(team, ahead)
                told = future.distribution(wins)
                mean = future.mean(wins)
                row["wins"] = {
                    "mean": won + mean.value, "error": mean.standard_error,
                    "values": [won + int(v) for v in told.values],
                    "chances": [float(p) for p in told.probabilities],
                }  # fmt: skip
                every = [self.wins(f.id, team) | ~future.plays_fixture(f.id) for f in ahead]
                none = [~self.wins(f.id, team) for f in ahead]
                row["all"] = _chance(future.estimate(_all(every)))
                row["none"] = _chance(future.estimate(_all(none)))
            found.append(row)
        return found

    def _played(self, game: str) -> bool:
        """Whether the seasons play a game: one of the table, or a listed one of a later round."""
        return game in self.future._place or game in self.future._knocked

    def streak(self, team: str, games: int = 5, way: str = "loses") -> dict:
        """The chance a team wins, or loses, each of its next games still to come.

        A run is asked of games that will be played, so one of a later round
        that may not be is refused, and so is a game the seasons do not play.
        """
        if way not in ("wins", "loses"):
            raise ValueError("a run is of games it wins or games it loses")
        if type(games) is not int or games < 1:
            raise ValueError("games is a whole number, 1 or more")
        team = self.season.competition.team(team).id
        future = self.future
        ahead = sorted((f for f in future.season.fixtures if team in f.sides
                        and f.result is None and f.status != "canceled"),
                       key=lambda f: (f.starts is None, f.starts and f.starts.timestamp(), f.id))  # fmt: skip
        if len(ahead) < games:
            raise Unsupported(f"{team} has {len(ahead)} games still to come, not {games}")
        ahead = ahead[:games]
        for f in ahead:
            if not self._played(f.id):
                raise Unsupported(
                    f"{f.id} is not played in these seasons: {_apart([f.id], future)}"
                )
            if future.estimate(future.plays_fixture(f.id)).probability < 1:
                raise Unsupported(f"{f.id} may not be played, and a run is of games that will be")
        asked = [(self.wins if way == "wins" else self._loses)(f.id, team) for f in ahead]
        return {"team": team, "way": way, "games": [f.id for f in ahead],
                **_chance(future.estimate(_all(asked)))}  # fmt: skip

    @staticmethod
    def _wins(team: str, games) -> Quantity:
        """How many of some games still to come a team wins."""
        parts = []
        for f in games:
            key, way = ("fixture", f.id), 1 if team == f.home else -1
            parts.append(Quantity(f"{team} wins {f.id}", {key},
                                  lambda c, key=key, way=way: (c[key] == way).astype(np.int64)))  # fmt: skip
        total = parts[0]
        for part in parts[1:]:
            total = total + part
        return total

    def _loses(self, game: str, team: str) -> Event:
        f = self.future.season.fixture(game)
        key, way = ("fixture", game), -1 if team == f.home else 1
        return Event(f"{team} loses {game}", {key}, lambda c: c[key] == way, family="game")

    # The season, and anything else of it.

    def wins(self, game: str, team: str) -> Event:
        """A team wins one of the games still to come."""
        return self.future.wins_fixture(game, team)

    def team(self, team: str):
        return self.future.team(team)

    def probability(self, event: Event) -> float:
        return self.future.probability(event)

    def estimate(self, event: Event):
        return self.future.estimate(event)

    def distribution(self, quantity: Quantity):
        return self.future.distribution(quantity)

    def mean(self, quantity: Quantity):
        return self.future.mean(quantity)

    def given(self, event: Event):
        """The simulated seasons in which something happens, and nothing else."""
        return self.future.given(event)

    def table(self) -> dict:
        """Each team's final record and places, and what is proved of them. See ``final``."""
        from .final import table

        return table(self)

    def postseason(self) -> dict:
        """Each round of the bracket: who reaches it, meets whom, and how. See ``final``."""
        from .final import postseason

        return postseason(self)

    def takes(self, question: str, level: float | None = None, back: int | None = None) -> dict:
        """Results of the games left that, put in together, bring the chance of something said in
        words up to a level, or back to where it was some days before the cutoff, as it was
        known then and asked the same way. See ``takes``."""
        from .ask import World, event
        from .takes import takes

        if (level is None) == (back is None):
            raise ValueError("give a level or how many days back, and only one of them")
        said, target = event(World(future=self.future), question)
        body = {"question": said, "selection": self.id, "since": None}
        if back is not None:
            if type(back) is not int or back < 1:
                raise ValueError("back is a whole number of days, 1 or more")
            then = self.selection.cutoff - timedelta(days=back)
            asked = self.selection.to_dict() | {"cutoff": stamp(then), "turned": None,
                                                "date": then.astimezone(self.zone).date().isoformat()}  # fmt: skip
            earlier = Forecast(self.app, self.app.select(asked))
            _, was = event(World(future=earlier.future), question)
            level = earlier.future.probability(was)
            body["since"] = {"cutoff": stamp(then), "selection": earlier.id, "chance": level}
            if level == 0:
                raise Unsupported(f"its chance was 0 then, at {stamp(then)}: there is nothing to "
                                  "bring it back to")  # fmt: skip
        return body | takes(self.future, target, level)

    def together(self) -> dict:
        """Whether the answers hold together as one simulated world. See ``together``."""
        from .together import together

        return together(self)

    def standings(self) -> list[dict]:
        return self.future.standings()

    def ask(self, question: str) -> dict:
        """A question in words, answered as the ask view answers it for this selection."""
        from .views import ask

        return ask(self.app, self.selection, question)

    # One game under way.

    def next(self, game: str) -> dict:
        """What may come next in a game, from where it stood at the cutoff, and the home side's
        chance after each. The game is followed by what was learned when it began, as the
        game view follows it.

        Where the selection turned one of its possessions, it goes on from
        that possession's other end, each way of reaching it weighted by its
        chance. What was put in that decides the game or whether it is
        played, or takes one of its players out, is refused: nothing here
        plays a game on under those.
        """
        place, world, s = self.place, self.world, self.selection
        self.future  # noqa: B018  Refused, or what was put in clashes: nothing to go on from.
        season = world.season
        f = season.fixture(game)
        put = s.scenario
        if game in put.force or game in put.move or game in put.cancel:
            raise Unsupported(f"what was put in decides how {game} ends or whether it is played")
        if set(f.sides) & set(put.withdrawn) or set(f.sides) & {
            o.get("team") for o in put.out.values()
        }:
            raise Unsupported(f"what was put in changes who plays in {game}")
        if f.status != "in_progress":
            raise Unsupported(f"{game} is not under way at {stamp(season.cutoff)}")
        body = {"game": game, "home": f.home, "away": f.away, "at": stamp(season.cutoff),
                "turned": None}  # fmt: skip
        if s.turned is not None and s.turned.game == game:
            turn = self.app._turn(place, s.cutoff, s.turned)
            policy = _plays(turn.provider, season, f)
            way = turn.ways[s.turned.way]
            ways = _after(place.rules, policy, turn.state, turn.last, s.turned.way)
            return body | {
                "turned": s.turned.to_dict(), "stood": _where(turn.state),
                "wins": way.law.wins(), "provider": turn.provider.name,
                "ways": [{"way": w, "chance": c, "wins": p} for w, c, p in ways],
            }  # fmt: skip
        actions = current(place.versions(world.reading, game))
        if not actions:
            raise Unsupported(f"no action of {game} is on record by {stamp(season.cutoff)}")
        provider = self.app._beforehand(place, season, f)
        policy = _plays(provider, season, f)
        state, last = policy.begin(place.rules, actions), actions[-1]
        if place.rules.terminal(state):
            raise Unsupported(f"{game} is over by its actions, and nothing comes next")
        ways = prospects(place.rules, policy, state, last)
        return body | {
            "stood": _where(state), "wins": policy.law(state, last).wins(),
            "provider": provider.name,
            "ways": [{"way": w.label, "chance": w.chance, "wins": w.law.wins()} for w in ways],
        }  # fmt: skip

    # All of it at once.

    def to_dict(self, day: date | str | None = None, days: int = WEEK) -> dict:
        """What the forecast view shows: every horizon, a day and the days after it."""
        body = {"selection": self.id, "horizons": [h.to_dict() for h in self.horizons()],
                "simulation": None, "day": None, "games": None, "week": None,
                "why": None}  # fmt: skip
        if self.world.refused or self.world.clash:
            return body | {"why": self.world.refused or self.world.clash}
        when = self._day(day)
        body |= {"day": when.isoformat(), "games": self.day(when),
                 "week": {"from": when.isoformat(), "days": days, "teams": self.week(when, days)},
                 "simulation": self.future.id}  # fmt: skip
        return body


def _won(f, team: str) -> int:
    """1 where a team won a game that is over, -1 where it lost and 0 otherwise."""
    way = f.result.winner
    return way if team == f.home else -way


def _where(state) -> dict:
    return {"home": state.home, "away": state.away, "period": state.period,
            "clock": state.clock, "ball": state.possession}  # fmt: skip


def _after(rules, policy, state, last, way: str) -> list[tuple[str, float, float]]:
    """What may come next once a possession ended one way, with the home side's chance after
    each. Every end of the possession that is told that way is played on, by its chance."""
    parts = [c for c in _checked(policy, state, last) if c.chance > 0 and c.label == way]
    total = fsum(c.chance for c in parts)
    event = EventKey(rules.sport.key, "any", "any", "any")
    held: dict[str, list[float]] = {}
    for c in parts:
        weight = c.chance / total
        after = Action(event, state.sequence + 1, groups={SIMULATED: 0}, **c.action)
        there = rules.apply(state, after)
        if rules.terminal(there):
            found = held.setdefault("the game is over", [0.0, 0.0])
            found[0] += weight
            found[1] += weight * policy.law(there, after).wins()
            continue
        for p in prospects(rules, policy, there, after, event=event):
            found = held.setdefault(p.label, [0.0, 0.0])
            found[0] += weight * p.chance
            found[1] += weight * p.chance * p.law.wins()
    ways = [(label, chance, won / chance) for label, (chance, won) in held.items() if chance > 0]
    return sorted(ways, key=lambda w: (-w[1], w[0]))


def _apart(ids: list[str], future) -> str:
    """Why the seasons do not play some games."""
    found = []
    for id in ids:
        f = future.season.fixture(id)
        if None in f.sides:
            why = "who is in it is not known"
        elif f.status == "unresolved":
            why = "its start has passed with nothing heard of it"
        elif f.stage != REGULAR:
            why = "it is not one of the games the bracket plays"
        else:
            why = "these seasons do not play it"
        found.append(f"{id}: {why}")
    return "; ".join(found)


def _all(events: list[Event]) -> Event:
    found = events[0]
    for event in events[1:]:
        found = found & event
    return found


def _chance(told) -> dict:
    return {"chance": told.probability, "error": told.standard_error}


def _spread(values: np.ndarray, chances: np.ndarray) -> dict:
    """The middle of some numbers and the range around it that holds INTERVAL of their chance."""
    order = np.argsort(values, kind="stable")
    values, chances = np.asarray(values)[order], np.asarray(chances)[order]
    held = np.cumsum(chances)

    def at(q: float) -> int:
        return int(values[min(int(np.searchsorted(held, q - 1e-12)), len(values) - 1)])

    low = (1 - INTERVAL) / 2
    return {"mean": float(values @ chances), "middle": at(0.5), "low": at(low),
            "high": at(1 - low), "interval": INTERVAL}  # fmt: skip


__all__ = ["CONDITIONAL", "STATUSES", "SUPPORTED", "UNAVAILABLE", "Forecast", "Horizon", "future"]
