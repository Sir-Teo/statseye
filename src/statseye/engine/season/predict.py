"""One place to predict from: games that are on, the next ones, whole seasons, and seasons gone by.

    from statseye.engine.season.predict import Desk

    desk = Desk(places, past=Traveller(others, folder="work/mine"), folder="work/mine")
    desk.answer("predict", desk.select())                           # what can be predicted now
    desk.act({"do": "call", "text": "Corran beats Dunmere", "chance": 0.6})
    desk.act({"do": "show", "text": "Corran wins the title"})       # the forecast, with no chance given

Somebody says how likely something is, and only then is told what the forecast
says of it. What they said is kept with the moment it was said at, and once the
results are in it is held to what came, by the same rule as in a season gone by
(see ``challenge`` and ``record``).

A chance is taken of what nobody here knows yet. The records have to have it open,
and, where the competition is a real one, the clock on the wall too: a game that has
begun since the records were made is no prediction any more, whatever they say.

What counts is the first chance given of each thing, and only where no forecast of
that day had been told here before it, and nothing later. So the other pages can be
looked at freely, and what is said after looking is kept and not counted.

The seasons gone by are an application of their own, with a clock and rules of their
own (``travel``, ``blind``). Nothing of them is worked out here. A season is either on or
gone by, and never both. What somebody said of games to come, of games that were on, of
how a season ends and of seasons gone by is told side by side and never added up.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import fsum
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from ..future import Unsupported
from . import blind, challenge, trust
from .application import Application, Place
from .ask import read as question_
from .phrases import event
from .predictions import _apart, _Asker
from .record import ENOUGH, steps, stood
from .settle import OPEN, YES, came_about, listed
from .timeline import UNUSABLE
from .travel import (
    Clock,
    Journal,
    Traveller,
    _given,
    _moment,
    clocked,
    folded,
    lines,
    picks,
    question,
    questions,
)

FRESH = timedelta(minutes=15)
"""How old the records may be for a chance to be taken of a game that is on."""
BACK = 7
"""Days that are looked back through for one on which an archive was complete."""
MANY = 50
"""Things that can be said in one go."""
AHEAD = 7
"""Days with games that are offered, the nearest first."""
QUIET = ("shell", "predict", "trust", "research")
"""Views that hold no forecast. All others tell one, or may."""
BEFORE, DURING, SEASON = "before", "during", "season"
KINDS = {
    BEFORE: "Games, before they began",
    DURING: "Games that were on",
    SEASON: "How a season ends",
}
"""What somebody's chances are told apart by. They are never added up."""
FORMAT = 2
"""What a step says of how it was written. From 2 on, every forecast the page told is a step of
its own, and a look says which view it was and the moment that view showed."""
UNSURE = ("the page told the forecast of that day for the same team wherever it was open, and what "
          "was kept then does not say whether it was")  # fmt: skip
CAN = ("who wins a game, who gets how far, who wins the title, how many games somebody wins at "
       "least, and in which place or better they finish")  # fmt: skip


# What is kept.


class Calls(Journal):
    """Everything that was said of what is to come, and what was looked at before it, in order.

    It is a file beside the rounds of seasons gone by, with one line for each step and none ever
    changed. Several programs may write to it, one after another.
    """

    def __init__(self, folder: str | Path | None = None):
        super().__init__(folder, "calls.jsonl")

    def add(self, step: Mapping) -> dict:
        if self.path is None:
            return super().add(step)
        import fcntl

        with open(self.path.with_suffix(".lock"), "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.fresh()
            return super().add(step)


@dataclass
class Thing:
    """One thing somebody said something of, and every time they did."""

    kind: str
    """One of ``KINDS``."""
    ask: dict
    """As ``challenge`` has it: some games and who wins, or where a team ends."""
    said: list[dict] = field(default_factory=list)
    told: bool = False
    """Whether its forecast was asked for, with a chance given or without."""
    last: str | None = None
    """The moment of the records at which its forecast was last told."""

    @property
    def first(self) -> dict | None:
        """The first chance that was given of it. The only one that can count."""
        return next((s for s in self.said if s["chance"] is not None), None)


def key(kind: str, ask: Mapping) -> tuple:
    """What makes two asks one thing: a game is one, whichever side it is asked of."""
    return (kind, *ask["games"]) if ask["games"] else (kind, ask["team"], ask["what"])


class Seen:
    """What somebody had been told of a season by some moment of their own, in the order it was.

    ``elsewhere`` gives, for a time of day where they sit, the questions without a name that were
    dealt to them by then and how far they had been in each season, in rounds of it as one gone by.
    """

    def __init__(self, season: tuple, zone: str, elsewhere: Callable | None = None):
        self.season, self.zone = season, ZoneInfo(zone)
        self.elsewhere = elsewhere or (lambda wall: ((), {}))
        self.furthest: datetime | None = None
        self.told: list[tuple] = []

    def looked(self, at: datetime) -> None:
        self.furthest = at if self.furthest is None else max(self.furthest, at)

    def tells(self, near, at: datetime, batch: int | None = None) -> None:
        """A forecast was told: ``near`` something, or of anything where it is None."""
        self.told.append((near, at, batch))

    def why(self, kind: str, ask: Mapping, at: datetime, wall: datetime,
            batch: int | None = None) -> str | None:  # fmt: skip
        """Why a chance of something that is given at a moment would not count, or None."""
        dealt, been = self.elsewhere(wall)
        of_them = [ask["team"]], ask["games"]
        if (max(self.furthest or at, been.get(self.season, at)) > at
                or any(blind.bears(x, self.season, ask["kind"], *of_them, at) for x in dealt)):  # fmt: skip
            return "later results had been looked at before it"
        if any(blind.foretold(x, self.season, of_them[0], at) for x in dealt):
            return "a forecast of that day had been told before it"
        day = lambda t: t.astimezone(self.zone).date()  # noqa: E731
        for near, then, of in self.told:
            if of is not None and of == batch:
                continue  # Said in one go, before any of it was told.
            if near == key(kind, ask):
                return "its forecast had been told before it"
            # One of a game that is on changes by the minute, so it is of its moment and not its day.
            soon = then >= at if kind == DURING else day(then) >= day(at)
            if soon and (near is None or kind == SEASON and near[:2] == (SEASON, ask["team"])):
                return "a forecast of that day had been told before it"
        return None

    def may(self, kind: str, ask: Mapping, at: datetime) -> bool:
        """Whether the page would have told a forecast of that day for the same team, had it been
        open: one of an earlier day was asked for, and the page tells such a one anew each day.
        Before every forecast it told was kept, nothing says whether it was open."""
        day = lambda t: t.astimezone(self.zone).date()  # noqa: E731
        return kind == SEASON and any(
            near is not None and near[:2] == (SEASON, ask["team"]) and near != key(kind, ask)
            and day(then) < day(at) for near, then, _ in self.told)  # fmt: skip


def things(taken: Iterable[Mapping], season: tuple, zone: str, elsewhere: Callable | None = None) -> tuple[dict[tuple, Thing], Seen]:  # fmt: skip
    """What was said of one season, the earliest first, each with why it does not count where it
    does not, and what had been seen of it by the end. ``elsewhere`` is as ``Seen`` has it."""
    made: dict[tuple, Thing] = {}
    seen = Seen(season, zone, elsewhere)
    for s in taken:
        if tuple(s["season"]) != season:
            continue
        at = instant(s["at"])
        if s["do"] == "look":
            if s["forecast"]:
                seen.tells(None, at)
        else:
            kind, ask = s["kind"], s["ask"]
            # What the page told again by itself is of no go: nothing was said with it.
            batch = None if s["do"] == "told" else s.get("batch", s["n"])
            one = made.setdefault(key(kind, ask), Thing(kind, ask))
            if s["do"] == "call":
                off = seen.why(kind, ask, at, instant(s["wall"]), batch)
                unsure = off is None and "format" not in s and seen.may(kind, ask, at)
                one.said.append({k: s.get(k) for k in ("n", "at", "wall", "chance", "why")}
                                | {"ask": ask, "off": UNSURE if unsure else off, "unsure": unsure})  # fmt: skip
            one.told, one.last = True, s["at"]
            seen.tells(key(kind, ask), at, batch)
        seen.looked(at)
    return made, seen


# What can be said.


def read(season, text: str, open_: Callable = lambda f: True) -> dict:
    """What somebody typed, as something that the results alone will settle.

    The next game of somebody is the next that a chance is still taken of, by ``open_``. Where
    there is none it is the next that is not over, so that it can be said why.
    """
    rules = season.competition
    x = question_(f"chance of {event(rules, text)}").to_dict()["of"]
    how, args = x.get("call"), x.get("of", ())
    team = lambda a: rules.team(a[0]["name"]).id  # noqa: E731
    if how == "beats":
        own = sorted((f for f in season.fixtures if f.remaining and f.starts is not None
                      and team(args) in f.sides), key=lambda f: (f.starts, f.id))  # fmt: skip
        f = trust._game(x, season, [f for f in own if open_(f)]) or trust._game(x, season, own)
        if f is None or team(args) not in f.sides:
            raise Unsupported("no such game of theirs is listed as still to be decided")
        return _game(f.id, team(args))
    what = None
    if how == "champion":
        what = "champion"
    elif how == "playoffs" and rules.bracket is not None:
        what = f"reaches {rules.bracket.field}"
    elif how == "reaches":
        what = f"reaches {args[1]['name']}"
    elif how == "finishes":
        what = args[1]["name"]
    elif how == "first":
        what = "place 1"
    elif "op" in x and x["right"].get("number") is not None:
        left, n = x["left"], int(x["right"]["number"])
        args = left.get("of", ())
        if left.get("call") == "wins" and len(args) == 1 and x["op"] in (">=", ">"):
            what = f"wins {n + (x['op'] == '>')}"
        elif left.get("call") == "seed" and (x["op"] == "<=" or x["op"] == "=" and n == 1):
            what = f"place {n}"
    if what is None or question(rules, what) is None:
        raise Unsupported(f"no chance is taken of that here: the results alone would not settle it. "
                          f"What can be said: {CAN}")  # fmt: skip
    return _ends(team(args), what)


def _game(id: str, team: str) -> dict:
    return {"kind": "games", "team": team, "games": [id], "least": 1}


def _ends(team: str, what: str) -> dict:
    return {"kind": "season", "team": team, "what": what, "games": []}


class Desk(Application):
    """The application on what is on now, with the seasons gone by beside it.

    ``now`` is the moment the records are read up to, for one that is tried out: an
    invented competition stands at its opening otherwise, a real one at the end of its
    records, and an archive at the last noon by which nothing was missing. Nothing after
    it is told by any view. ``wall`` gives the time of day
    where somebody sits. ``past`` is a ``Traveller`` on the seasons gone by. ``source`` says,
    at a moment on the wall, which records were looked at and which were taken, where they were
    found and not given: see ``sources``.
    """

    def __init__(self, places: Iterable[Place], *, past: Traveller | None = None,
                 now: str | datetime | None = None, folder: str | Path | None = None,
                 wall: Callable[[], datetime] | None = None,
                 source: Callable[[datetime], dict] | None = None, **given):  # fmt: skip
        places, self.source = list(places), source
        if now is not None and sum(p.open is not None for p in places) != 1:
            raise ValueError("a moment is given with one competition")
        places = [_opened(p, now) for p in places]
        super().__init__(places, folder=folder, **given)
        self.wall = wall or (lambda: datetime.now().astimezone())
        self.past = past
        self.seasons = {
            p.key: (*p.key, str(p.records.competition.season)) for p in places if p.open is not None
        }
        """Each competition's season, by what tells it from every other."""
        if past is not None:
            if both := sorted({k[:3] for k in past.whole} & set(self.seasons.values())):
                raise ValueError("a season is either on or gone by. Given as both: "
                                 + "; ".join(" ".join(x) for x in both))  # fmt: skip
            past.desk = True
        self.calls, self._step = Calls(folder), threading.RLock()
        self.rounds, self._folded = Journal(folder), {}
        """What was done in seasons gone by, also in one that is taken for the one that is on."""

    def allows(self, name: str, selection) -> None:
        """Nothing is refused. What was looked at is written down, since it says what a chance that
        is given afterwards is worth: the view, and the moment it showed. That of ``predict`` is
        always now, whatever moment was selected, and it tells what came of things until then."""
        if (season := self.seasons.get((selection.sport, selection.competition))) is None:
            return
        place = self.places[selection.sport, selection.competition]
        at = place.end if name == "predict" else selection.cutoff
        told = {"do": "look", "season": list(season), "at": stamp(at),
                "forecast": name not in QUIET, "view": name}  # fmt: skip
        with self._step:
            if not any(told.items() <= s.items() for s in self.calls.fresh()):
                self._add(told)

    def _add(self, step: Mapping) -> dict:
        return self.calls.add({**step, "wall": self.wall().isoformat(timespec="seconds"),
                               "format": FORMAT})  # fmt: skip

    def tells(self, place: Place, one: Thing) -> None:
        """The page told the forecast of something again, at a later moment than it was last told
        at. That is kept, since it is news to whoever sees it, whether they asked or not."""
        at = stamp(place.end)
        told = {"do": "told", "season": list(self.seasons[place.key]), "at": at,
                "kind": one.kind, "ask": one.ask}  # fmt: skip
        with self._step:
            if not any(told.items() <= s.items() for s in self.calls.fresh()):
                self._add(told)
        one.last = at

    def things(self, place: Place) -> tuple[dict[tuple, Thing], Seen]:
        """What was said of the season of one competition here, and what was seen of it."""
        season = self.seasons[place.key]
        with self._step:
            taken = list(self.calls.fresh())
        return things(taken, season, place.records.competition.zone, self._elsewhere)

    def _elsewhere(self, wall: datetime) -> tuple:
        """The questions without a name, and how far in each season, by a time of day here."""
        with self._step:
            steps_ = self.rounds.fresh()
            n = sum(instant(s["wall"]) <= wall for s in steps_)
            if n not in self._folded:
                self._folded[n] = folded(steps_[:n])[1:3]
            return self._folded[n]

    # Taking a step.

    def act(self, body: Mapping) -> dict:
        """Keeps a chance of something, or tells its forecast without one, or does several of these
        in one go, as ``rows``. Nothing else is done."""
        if not isinstance(body, Mapping):
            raise ValueError("a step is an object")
        if "rows" not in body:
            return self.acts([body])[0]
        rows, chosen = body["rows"], body.get("selection")
        if not isinstance(rows, list) or not 0 < len(rows) <= MANY:
            raise ValueError(f"say from 1 to {MANY} things in one go")
        if extra := sorted(set(body) - {"rows", "selection", "after"}):
            raise ValueError(f"several things in one go take no {', '.join(extra)}")
        if not all(isinstance(r, Mapping) and "selection" not in r for r in rows):
            raise ValueError("each is an object, and all are of one selection")
        return {"rows": self.acts([{**r, "selection": chosen} for r in rows])}

    def acts(self, bodies: Iterable[Mapping]) -> list[dict]:
        """Several of them, or none: where one cannot be taken, nothing is kept of the others. What
        is said in one go was all said before any of it was told."""
        made = [self._taken(body) for body in bodies]
        if len({key(step["kind"], step["ask"]) for step, _ in made}) < len(made):
            raise ValueError("one thing is said twice")
        with self._step:
            batch = None
            for step, _ in made:
                kept = self._add(step if batch is None else {**step, "batch": batch})
                batch = kept["n"] if batch is None else batch
        return [{"kept": step["do"] == "call", "words": words_,
                 **{k: step[k] for k in ("kind", "ask", "chance", "why") if k in step}}
                for step, words_ in made]  # fmt: skip

    def _taken(self, body: Mapping) -> tuple[dict, str]:
        """One step as it will be kept, and what it is about in words."""
        body = {k: v for k, v in body.items() if v is not None}
        do, chosen = body.pop("do", None), body.pop("selection", None) or {}
        body.pop("after", None)
        if do not in ("call", "show"):
            raise ValueError(f"{do!r} is no step here. These are: call, show")
        takes = {"text", "game", "team", "what"} | ({"chance", "why"} if do == "call" else set())
        if extra := sorted(set(body) - takes):
            raise ValueError(f"{do} takes no {', '.join(extra)}")
        if chosen.get("scenario") or chosen.get("turned"):
            raise Unsupported("you are in a season that did not happen. Go back to the one that "
                              "did first")  # fmt: skip
        place = self._place(chosen.get("sport"), chosen.get("competition"))
        if place.open is None:
            raise Unsupported(place.lacks.get("season", "no season of this competition is here"))
        given = {}
        if do == "call":
            if "chance" not in body:
                raise ValueError("say how likely it is, from 0 to 100%")
            given = _given(chance=body.pop("chance"), why=body.pop("why", None))
            given = {"chance": given["chance"], "why": given["why"]}
        season = place.read(place.end).season
        ask = self._asked(place, season, **body)
        step = {"do": do, "season": list(self.seasons[place.key]), "at": stamp(place.end),
                "kind": self._kind(place, season, ask), "ask": ask, **given}  # fmt: skip
        return step, stood(ask, season)["words"]

    def _asked(self, place, season, text=None, game=None, team=None, what=None) -> dict:
        """What a step is about: in words, or a game and who wins it, or a team and where it ends."""
        if text is not None:
            if {game, team, what} != {None}:
                raise ValueError("say it in words, or by a game or a team, and not both")
            return read(season, text, lambda f: self.closed(place, season, f) is None)
        rules = season.competition
        if team is None or (game is None) == (what is None):
            raise ValueError("say who it is of, and either the game or how the season ends")
        team = rules.team(team).id
        if game is not None:
            if (f := listed(season, str(game))) is None:
                raise KeyError(f"no game {game} is listed")
            if team not in f.sides:
                raise ValueError(f"{rules.team(team).name or team} is not in that game")
            return _game(f.id, team)
        if question(rules, what) is None:
            raise KeyError(f"{what!r} is not asked of a team here")
        return _ends(team, what)

    def _kind(self, place: Place, season, ask: Mapping) -> str:
        """Which of ``KINDS`` it is now. Refused where nothing can be predicted of it any more."""
        if ask["kind"] == "games":
            f = listed(season, ask["games"][0])
            if why := self.closed(place, season, f):
                raise Unsupported(why)
            return DURING if f.status == "in_progress" else BEFORE
        if (stands := came_about(season, ask["team"], ask["what"])) != OPEN:
            raise Unsupported("that has come about already" if stands == YES else
                              "that can no longer be")  # fmt: skip
        if why := self._ended(place, season):
            raise Unsupported(why)
        return SEASON

    def closed(self, place: Place, season, f) -> str | None:
        """Why no chance is taken of a game, or None where one is."""
        if f.status == "settled":
            return "it is over"
        if f.status == "canceled":
            return "it was called off"
        if None in f.sides:
            return "nobody knows yet who plays in it"
        if f.starts is None:
            return "no day is set for it"
        if f.status == "postponed":
            return "it was put off, and no new day is set for it"
        at, wall = place.end, self.wall()
        if f.status == "in_progress":
            if not place.invented and wall - at > FRESH:
                return (f"it was on at {_says(at, season)}, when these records were made, and they "
                        "are too old to say anything of now")  # fmt: skip
            # Records can be made now of a source that stopped telling of it long ago.
            heard = self.heard(place, f)
            if not place.invented and (heard is None or wall - heard > FRESH):
                return ("nothing was heard of it since " + ("it began" if heard is None else
                        _says(heard, season)) + ", and that is too old to say anything of now")  # fmt: skip
            return None
        if f.starts <= at:
            return "it has begun, and nothing of it is on record here"
        if not place.invented and f.starts <= wall:
            return (f"it has begun since. These records stop at {_says(at, season)}, and do not "
                    "know it")  # fmt: skip
        return None

    def heard(self, place: Place, f=None) -> datetime | None:
        """When anything was last heard of a game by these records, or of any game at all.

        Records are as old as what they last heard, whenever they were copied or read."""
        if f is None:
            known = [x.known_at for x in place.read(place.end).season.fixtures
                     if x.known_at is not None and x.known_at <= place.end]  # fmt: skip
            return max(known, default=None)
        try:
            last = place.read(place.end).actions(f.id)[1]
        except UNUSABLE:
            last = None
        return max((x for x in (last, f.known_at) if x is not None), default=None)

    def _ended(self, place: Place, season) -> str | None:
        """Why nothing is said any more of how a season ends."""
        if place.invented:
            return None
        starts = [f.starts for f in season.fixtures if f.starts is not None]
        if starts and max(starts) <= self.wall():
            return "the last game listed has begun since these records were made"
        return None


def _opened(place: Place, now) -> Place:
    """A competition as it stood at a moment, and nothing after it."""
    if place.open is None:
        return place
    zone = place.records.competition.zone
    at = place.opening or (_complete(place, ZoneInfo(zone)) if place.rebuilt else place.end)
    if now is not None:
        at = _moment(now, ZoneInfo(zone)) if isinstance(now, str) else instant(now)
    if not place.start <= at <= place.end:
        raise ValueError(f"{place.title} is on record from {stamp(place.start)} to "
                         f"{stamp(place.end)}")  # fmt: skip
    return place if at == place.end else clocked(place, Clock(at, zone))


def _complete(place: Place, zone: ZoneInfo) -> datetime:
    """The last noon at which every game of an archive that had begun had its result, or its end.

    An archive can end with a night of which some results are not in it yet. Nothing is forecast
    from there, and a day before it can be.
    """
    for back in range(BACK):
        day = place.end.astimezone(zone).date() - timedelta(days=back)
        noon = _moment(day.isoformat(), zone)
        if noon <= place.start:
            break
        if noon <= place.end and not any(
            f.status == "unresolved" for f in place.read(noon).season.fixtures
        ):
            return noon
    return place.end


def _says(at: datetime, season) -> str:
    return Clock(at, season.competition.zone).says()


# The page.


def predict(app: Application, s, day: str | None = None, team: str | None = None) -> dict:
    """What can be predicted now, what somebody said of it, and how they have done so far.

    It is always of now, whatever else was selected. No forecast is in it but of things that a
    chance was given of, or that were asked to be told without one.
    """
    if not isinstance(app, Desk):
        raise Unsupported("chances of your own are kept by the command predict, and not here")
    place = app.place(s)
    if place.open is None or place.provider is None:
        raise Unsupported(place.lacks.get("season", "no season of this competition is here"))
    now = app.select({"sport": s.sport, "competition": s.competition, "cutoff": place.end,
                      "draws": s.draws, "seed": s.seed})  # fmt: skip
    world = app.world(now)
    body = _page(app, place, world, day, team)
    if body.pop("news"):
        # A forecast was told again that had not been at this moment. Whatever else is of the same
        # team would not count from here on, and the page that tells the one says so of the other.
        body = _page(app, place, world, day, team)
        body.pop("news")
    return body


def _page(app: Desk, place: Place, world, day: str | None, team: str | None) -> dict:
    season, (held, seen) = world.season, app.things(place)
    teller = _Teller(app, world, held, seen)
    wall = app.wall()
    real = not place.invented
    coming = sorted((f for f in season.fixtures if app.closed(place, season, f) is None
                     and f.status != "in_progress"), key=lambda f: (f.starts, f.id))  # fmt: skip
    days: dict[str, int] = {}
    for f in coming:
        d = season.day(f).isoformat()
        days[d] = days.get(d, 0) + 1
    offered = dict(list(days.items())[:AHEAD])
    if day is not None and day not in days:
        raise Unsupported(f"no game that can still be predicted is listed for {day}")
    day = day or next(iter(days), None)
    # Also those of a postseason, which are not among what is left of the table.
    begun = [f for f in season.fixtures if f.remaining and f.status != "postponed"
             and f.starts is not None and place.end < f.starts <= wall]  # fmt: skip
    # Those that had begun by the records, of which they know nothing: on, over or put off.
    silent = [f for f in season.fixtures if f.status == "unresolved"
              and (f.starts is None or f.starts <= place.end)]  # fmt: skip
    heard = app.heard(place)
    today = (wall if real else place.end).astimezone(
        ZoneInfo(season.competition.zone)).date()  # fmt: skip
    on = [f for f in season.fixtures if f.status == "in_progress"]
    none = "no game that can still be predicted is listed"
    return {
        "now": {"at": stamp(place.end), "says": _says(place.end, season), "wall": wall.isoformat(timespec="seconds"),
                "invented": place.invented, "today": today.isoformat(),
                "tomorrow": (today + timedelta(days=1)).isoformat(),
                "old": max(0, (wall - place.end).days) if real else 0,
                "begun": len(begun) if real else 0, "unresolved": len(silent),
                "heard": heard and stamp(heard), "heard_says": heard and _says(heard, season),
                "simulation": world.before and world.before.id, "refused": world.refused},
        "source": app.source and app.source(wall),
        "on": {"rows": [teller.game(f) for f in sorted(on, key=lambda f: (f.starts, f.id))],
               "why": None if on else _quiet(app, place, wall, len(silent))},
        "next": {"day": day, "days": [{"day": d, "games": n} for d, n in offered.items()],
                 "rows": [teller.game(f) for f in coming if season.day(f).isoformat() == day],
                 "why": None if day else none},
        "season": _season(app, place, season, teller, team),
        "past": _past(app),
        "mine": _mine(app, place, season, held),
        "record": tally(app),
        "cut": app.calls.cut,
        "news": teller.news,
    }  # fmt: skip


def _quiet(app: Desk, place: Place, wall: datetime, silent: int = 0) -> str:
    """Why no game is on, by records that may be older than the last minutes, or that heard
    nothing of games that should have begun: then it is not known, and that is said."""
    if silent:
        return (f"{silent} {'game' if silent == 1 else 'games'} should have begun by these records, "
                f"and nothing was heard of {'it' if silent == 1 else 'them'}. Whether one is on is "
                "not known here")  # fmt: skip
    if not place.invented and wall - place.end > FRESH:
        return ("these records are not of this minute, so what is on now is not known here. A game "
                "that is on can be predicted from a service that is running")  # fmt: skip
    return "no game is on"


class _Teller:
    """Rows of things that can be predicted, each with the forecast only where it may be told."""

    def __init__(self, app: Desk, world, held: Mapping[tuple, Thing], seen: Seen):
        self.app, self.world, self.held, self.seen = app, world, held, seen
        self.asker = None if world.before is None else _Asker(world.before)
        self.news = False
        """Whether a forecast was told here that had not been told at this moment before."""

    def row(self, kind: str, ask: Mapping, open_: bool = True) -> dict:
        one = self.held.get(key(kind, ask)) or Thing(kind, ask)
        # Of what is settled there is no forecast any more. Otherwise it is told for whom a chance
        # was given last, so that the two can be set side by side.
        told = one.told and open_
        if told and one.last != stamp(self.world.place.end):
            self.app.tells(self.world.place, one)
            self.news = True
        return {
            "kind": kind, "ask": ask, "said": one.said,
            "told": self.forecast(one.said[-1]["ask"] if one.said else ask) if told else None,
            # Why the chance that was given does not count, or why one given now would not.
            "off": one.first["off"] if one.first else self.seen.why(kind, ask, self.world.place.end, self.app.wall()),
        }  # fmt: skip

    def forecast(self, ask: Mapping) -> dict:
        """What the forecast says now, or why it says nothing."""
        none = {"value": None, "error": None, "word": None, "how": None, "team": ask["team"]}
        if self.asker is None:
            return none | {"why": self.world.refused}
        try:
            if ask["games"]:
                future = self.asker.future
                f = listed(future.season, ask["games"][0])
                if f.id not in future._place and f.id not in future._knocked:
                    return none | {"why": _apart([f.id], future).removeprefix(f"{f.id}: ")}
                said = self.asker("chance", self.asker.result(f, ask["team"]))
            else:
                said = self.asker("chance", self.asker.outcome(ask["team"], ask["what"]))
        except Unsupported as why:
            return none | {"why": str(why)}
        return {k: said[k] for k in ("value", "error", "word", "why", "how")} | {
            "team": ask["team"]}  # fmt: skip

    def game(self, f) -> dict:
        from .views import _live

        place, season = self.world.place, self.world.season
        kind = DURING if f.status == "in_progress" else BEFORE
        return {
            "game": f.id, "home": f.home, "away": f.away, "starts": f.starts and stamp(f.starts),
            "stage": f.stage, "live": _live(self.world, f)["live"] if kind == DURING else None,
            "closed": self.app.closed(place, season, f),
            "trust": trust.of_game(self.app, place, season, f.id),
            **self.row(kind, _game(f.id, f.home)),
        }  # fmt: skip


def _season(app: Desk, place: Place, season, teller: _Teller, team: str | None) -> dict:
    """How the season ends for one team: what can be said of it, and what cannot any more."""
    rules = season.competition
    offered = picks(season)
    if team is not None:
        team = rules.team(team).id
    else:
        said = [x.ask["team"] for x in teller.held.values() if x.kind == SEASON]
        team = said[-1] if said else offered[0]["team"] if offered else rules.ids[0]
    asked = [*questions(rules), *lines(season, [team]).get(team, [])]
    # One with a number is no more among those offered once the table has moved, and is told on.
    more = {x.ask["what"] for x in teller.held.values()
            if x.kind == SEASON and x.ask["team"] == team} - {q["what"] for q in asked}  # fmt: skip
    asked += [question(rules, w) for w in sorted(more)]
    why, rows = app._ended(place, season), []
    for q in asked:
        stands = came_about(season, team, q["what"])
        rows.append({
            "what": q["what"], "words": q["words"], "note": q["note"], "stands": stands,
            "closed": why or (None if stands == OPEN else "it has come about" if stands == YES
                              else "it can no longer be"),
            "trust": trust.told_of(app, place, season, q["what"], team),
            **teller.row(SEASON, _ends(team, q["what"]), stands == OPEN),
        })  # fmt: skip
    return {"team": team, "rows": rows, "why": why,
            "picks": [{"team": x["team"], "words": x["words"]} for x in offered]}  # fmt: skip


# What came of it.


def _late(place: Place, season, x: Thing) -> bool:
    """Whether a game had begun when a chance was given of it, by what is known of it now."""
    if x.kind != BEFORE or (f := listed(season, x.ask["games"][0])) is None or f.starts is None:
        return False
    s = x.first
    return f.starts <= instant(s["at"]) or not place.invented and f.starts <= instant(s["wall"])


def came(place: Place, season, x: Thing) -> dict:
    """What came of something a chance was given of, and whether that chance counts."""
    s = x.first
    how = stood(s["ask"], season)
    over = how["over"]
    why = s["off"] or ("the game had begun" if _late(place, season, x) else None)
    void = how["stands"] == challenge.VOID
    return {"stands": how["stands"], "over": over, "words": how["words"],
            "why": why or ("it was called off" if void else None),
            "score": challenge.score(s, how["stands"] == YES)["low"] if over else None}  # fmt: skip


def _mine(app: Desk, place: Place, season, held: Mapping[tuple, Thing]) -> list[dict]:
    """Everything a chance was given of in this season, the latest first, and what came of it."""
    rows = [{"kind": x.kind, "ask": x.first["ask"], "said": x.said, **came(place, season, x)}
            for x in held.values() if x.first]  # fmt: skip
    return sorted(rows, key=lambda r: -r["said"][0]["n"])


def tally(app: Desk) -> list[dict]:
    """How somebody has done, by what it was of. No two kinds are put together, and how seasons
    end is only listed: many things hang on one end, and they are not many trials."""
    rows: dict[str, list[dict]] = {k: [] for k in KINDS}
    left = {k: dict.fromkeys(("open", "aided", "void", "unsure"), 0) for k in KINDS}
    for place in app.places.values():
        if place.open is None:
            continue
        season = place.read(place.end).season
        for x in app.things(place)[0].values():
            if x.first is None:
                continue
            how = came(place, season, x)
            if how["stands"] == challenge.VOID:
                left[x.kind]["void"] += 1
            elif x.first["unsure"]:
                left[x.kind]["unsure"] += 1
            elif how["why"]:
                left[x.kind]["aided"] += 1
            elif not how["over"]:
                left[x.kind]["open"] += 1
            else:
                rows[x.kind].append({"chance": x.first["chance"], "came": how["stands"] == YES,
                                     "score": how["score"], "ask": x.ask})  # fmt: skip
    found = []
    for k, words in KINDS.items():
        n, held = len(rows[k]), rows[k]
        told = {"key": k, "words": words, "answers": n, "enough": ENOUGH, "left": left[k],
                "came": sum(x["came"] for x in held), "said": None, "score": None, "due": None,
                "steps": []}  # fmt: skip
        if n and k != SEASON:
            told |= {"said": fsum(x["chance"] for x in held),
                     "score": fsum(x["score"] for x in held) / n,
                     "due": fsum(x["chance"] * (1 - x["chance"]) for x in held) / n,
                     "steps": steps(held)}  # fmt: skip
        found.append(told)
    return found


def _past(app: Desk) -> dict:
    """What there is of seasons gone by, as their own application tells it: no more than its clock
    and its rules allow, and nothing at all of them while a question without a name is on."""
    t = app.past
    body = {"why": None, "hidden": False, "seasons": [], "round": None, "played": 0, "dealt": 0,
            "record": None}  # fmt: skip
    if t is None:
        return body | {"why": "no season gone by was opened beside this one"}
    if t.hides:
        return body | {"hidden": True}
    told = t.answer("travel", t.select())["data"]
    r, questions_ = told["round"], {q["what"]: q["words"] for q in told["questions"]}
    if r is not None:
        place = t.whole[t.round.place]
        name = r["team"] and (place.names.get(r["team"])
                              or place.records.competition.team(r["team"]).name)  # fmt: skip
        r = {"at": r["now"], "zone": told["clock"]["zone"], "title": place.title, "team": name,
             "words": r["team"] and questions_[r["what"]], "step": told["step"]}  # fmt: skip
    # What was kept of rounds takes a while to be read the first time.
    n = len(t.journal.steps)
    sums = app._job(("past", n), lambda tell: t.answer("record", t.select())["data"])
    return body | {
        "seasons": [p["title"] for p in told["places"]], "round": r,
        "played": told["played"]["rounds"], "dealt": sum(b.over for b in t.blinds),
        "record": {"answers": sums["points"], "enough": sums["enough"], "score": sums["score"]},
    }  # fmt: skip


# To read.


def words(body: Mapping, name: Callable = lambda t: t) -> str:
    """The page as text."""
    pct = lambda x: f"{100 * x:.0f}%"  # noqa: E731
    cap = lambda t: t[:1].upper() + t[1:]  # noqa: E731
    now, out = body["now"], ["# What can be predicted now", ""]
    out.append(
        f"As known at {now['says']}." + (" Everything here is made up." if now["invented"] else "")
    )
    if now["begun"]:
        out.append(f"{now['begun']} games have begun since, and nothing of them is known here.")
    if now["unresolved"]:
        out.append(f"{now['unresolved']} games should have begun by then, and nothing was heard of "
                   "them.")  # fmt: skip
    if now["heard_says"]:
        out.append(f"The last that was heard of any game is of {now['heard_says']}.")
    if body.get("source"):
        from .sources import words as found

        out += ["", found(body["source"])]

    def line(r, words_) -> str:
        said = [x for x in r["said"] if x["chance"] is not None]
        own = f"you said {pct(said[0]['chance'])}" if said else "no chance given"
        if said and said[0]["ask"]["team"] != r["ask"]["team"]:
            own += f" for {name(said[0]['ask']['team'])}"
        if len(said) > 1:
            own += f", then {', '.join(pct(x['chance']) for x in said[1:])}"
        if (t := r["told"]) is not None:
            of = f" for {name(t['team'])}" if t["team"] != r["ask"]["team"] else ""
            own += (f"; the forecast says {pct(t['value'])}{of}" if t["value"] is not None
                    else f"; the forecast says nothing: {t['why']}")  # fmt: skip
        if said and r["off"]:
            own += f". Not counted: {r['off']}"
        return f"- {words_}: {own}. {r['trust']['says']}" + (f". {cap(r['closed'])}" if r["closed"]
                                                             else "")  # fmt: skip

    out += ["", "## On now", ""]
    for r in body["on"]["rows"]:
        stands = r["live"]
        at = f" ({stands['home']}–{stands['away']})" if stands else ""
        out.append(line(r, f"{r['game']}: {name(r['home'])} beats {name(r['away'])}{at}"))
    if body["on"]["why"]:
        out.append(f"{cap(body['on']['why'])}.")
    out += ["", f"## The next games{': ' + body['next']['day'] if body['next']['day'] else ''}", ""]
    out += [line(r, f"{r['game']}: {name(r['home'])} beats {name(r['away'])}")
            for r in body["next"]["rows"]]  # fmt: skip
    if body["next"]["why"]:
        out.append(f"{cap(body['next']['why'])}.")
    if len(body["next"]["days"]) > 1:
        out += ["", "Days to come: " + ", ".join(f"{d['day']} ({d['games']})" for d in body["next"]["days"])]  # fmt: skip
    out += ["", f"## How the season ends: {name(body['season']['team'])}", ""]
    out += [line(r, r["words"]) for r in body["season"]["rows"]]
    past = body["past"]
    out += ["", "## Seasons gone by", ""]
    if past["why"]:
        out.append(f"{cap(past['why'])}.")
    elif past["hidden"]:
        out.append(
            "A question without a name is on. Nothing else is told of them until it is over."
        )
    else:
        out += [f"- {t}" for t in past["seasons"]]
        out.append(
            f"\n{past['played']} rounds and {past['dealt']} questions without a name so far."
        )
    out += ["", "## How you have done", "", "| | Answers | Mean score | Due if each was right | Open | Not counted |",
            "|---|---|---|---|---|---|"]  # fmt: skip
    num = lambda x: "" if x is None else f"{x:.3f}"  # noqa: E731
    for r in body["record"]:
        out.append(f"| {r['words']} | {r['answers']} | {num(r['score'])} | {num(r['due'])} | "
                   f"{r['left']['open']} | "
                   f"{r['left']['aided'] + r['left']['void'] + r['left']['unsure']} |")  # fmt: skip
    if (p := past["record"]) is not None:
        s = p["score"] or {"mean": None, "due": None}
        out.append(f"| Seasons gone by | {p['answers']} | {num(s['mean'])} | {num(s['due'])} | | |")
    out += ["", f"0 is best, and always saying 50% gets 0.25. Below {ENOUGH} answers it is mostly luck. "
            "The rows are never added up."]  # fmt: skip
    return "\n".join(out)


__all__ = ["Calls", "Desk", "FRESH", "KINDS", "Seen", "Thing", "came", "key", "predict", "read", "tally",
           "things", "words"]  # fmt: skip
