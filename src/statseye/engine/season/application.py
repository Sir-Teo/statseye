"""Every page in one application, with one selection that all of them share.

    app = Application(invented(folder))
    here = app.select({"cutoff": "2026-11-05T01:10:00Z"})
    app.answer("today", here)

A ``Selection`` says which sport and competition, which day, what was
known, what is put in otherwise, and how many seasons are played from
which seed. From it comes one simulation, and every view is read off
that one. So the same question has one answer wherever it is asked, and
each answer names the selection and the simulation it belongs to.

The way back is part of it. A chance comes apart into the games that
moved it (``trace``), a game into its possessions (``game``), and a
possession into who was in it and what else could have come of it
(``possession``). Put one of those in (``Turned``) and everything is
shown of the season that would have followed, as of that moment.

The records are taken to be at rest. What has been worked out is kept, so
records added later with times before a cutoff are not seen until it is
made again.

``server.serve`` shows it in a browser on this computer. It listens on no
other address, and nothing here asks a source for anything.
"""

import json
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import Future, wait
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import cached_property
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, digest, identifier, instant, stamp
from ..future import Unsupported
from ..grammar import current
from ..rules import SportRules
from ..trajectory import prospects
from ..units import units
from . import explorer
from .change import SeasonComparison, rewritten
from .chronicle import _effects, _steps, followed, shares
from .competition import REGULAR
from .dashboard import _asked, _field, _share
from .people import Book
from .providers import Matchup
from .refresh import refresh
from .snapshot import Season
from .timeline import Projector, Records, _plays, _write
from .workspace import Scenario

FORMAT = 1
DRAWS, SEED = 4_000, 42
MOST = 100_000
"""Seasons to a simulation, at most, so that a slip of the hand does not stop the machine."""
HELD = 96
"""Things worked out that are kept in memory."""
JOBS = 24
"""Finished long answers that are kept, pages among them."""
READ = 8
"""Readings of the records that each thread keeps."""
EVERY = timedelta(minutes=10)
"""Between the projections of a night."""


# What there is to look at.


@dataclass(frozen=True)
class Place:
    """One competition as the application holds it: its records, its chances and its players."""

    sport: str
    competition: str
    title: str
    note: str
    rules: SportRules
    invented: bool = False
    open: Callable[[], Records] | None = None
    """Opens the records. Each thread has its own, since a ledger belongs to one."""
    provider: object | None = None
    """A provider, or a function from a season as read to one."""
    start: datetime | None = None
    end: datetime | None = None
    """The first cutoff and the last."""
    opening: datetime | None = None
    """The cutoff to begin with. The last, where none is given."""
    back: int | None = None
    """How many days a chance is followed back if nobody says. None goes to the start."""
    people: Mapping = field(default_factory=dict)
    """What ``people.Book`` takes: lines, reports, floors, names and the like."""
    actions: Callable[[str], object] | None = None
    """A game's actions from elsewhere than the records, as ``chronicle.Told``."""
    played: Mapping[str, explorer.Played] = field(default_factory=dict)
    """Games that belong to no season here."""
    names: Mapping[str, str] = field(default_factory=dict)
    numbers: Mapping[str, str] = field(default_factory=dict)
    """Who somebody in the actions is by the number used everywhere else, where those differ."""
    planned: tuple[str, ...] = ()
    rebuilt: str = ""
    """What of it was put together afterwards, where that is so. Every page says it."""
    told: tuple[str, ...] = ()
    """What else there is to say of where its records are from."""
    lacks: Mapping[str, str] = field(default_factory=dict)
    partial: bool | None = False
    """What a ``Projector`` takes: None projects a season without the games that nobody lists yet."""
    unset: Callable[[str], bool] | None = None
    """Whether a game was only added once the season was on, by its ID, where the records have it
    from the first. ``travel`` keeps it back until it begins."""
    hours: bool = True
    """Whether the hour of each game is known. Without it the pages tell only the day."""
    # Not given to a copy: one made with other records has to open those.
    _own: threading.local = field(
        init=False, default_factory=threading.local, compare=False, repr=False
    )

    @property
    def key(self) -> tuple[str, str]:
        return self.sport, self.competition

    @property
    def records(self) -> Records:
        if self.open is None:
            raise Unsupported(self.lacks.get("season", "no season of this competition is here"))
        if not hasattr(self._own, "records"):
            self._own.records = self.open()
        return self._own.records

    def close(self) -> None:
        """Release this thread's connections and cached readings without opening any new ones."""
        records = self._own.__dict__.pop("records", None)
        self._own.__dict__.pop("read", None)
        if records is None:
            return
        ledgers = [db for source in records.sources for db in (source.ledger, source.plays)]
        if records.identity is not None:
            ledgers.append(records.identity.ledger)
        with ExitStack() as cleanup:
            for ledger in dict.fromkeys(ledgers):
                if ledger is not None:
                    cleanup.callback(ledger.close)

    def read(self, cutoff: datetime, watermarks=None):
        """The season at a cutoff, for this thread. The last few are kept."""
        held = self._own.__dict__.setdefault("read", OrderedDict())
        marks = self.records.watermarks(watermarks)
        key = cutoff, canonical(marks)
        if key not in held:
            held[key] = self.records.read(cutoff, marks)
            if len(held) > READ:
                held.popitem(last=False)
        held.move_to_end(key)
        return held[key]

    def chances(self, season: Season):
        made = self.provider
        return made if made is None or hasattr(made, "law") else made(season)

    def versions(self, reading, id: str) -> tuple:
        """Everything that had been said of a game's actions by the reading's cutoff."""
        found = reading.versions(id)[0]
        if not found and self.actions is not None and (told := self.actions(id)) is not None:
            cutoff = reading.season.cutoff
            found = tuple(a for a in told.actions if a.available_at and a.available_at <= cutoff)
        if not self.numbers:
            return found
        who = self.numbers
        return tuple(replace(a, actors=tuple(who.get(p, p) for p in a.actors)) for a in found)

    def book(self, season: Season) -> Book:
        if not self.people:
            raise Unsupported(
                self.lacks.get("players", "who played is not on record of this competition")
            )
        return Book(season, **self.people)


# What is selected.


@dataclass(frozen=True)
class Turned:
    """One possession of a game that went another way than it did."""

    game: str
    possession: int
    way: str
    """What came next instead, by the name ``trajectory.prospects`` gives it."""

    def to_dict(self) -> dict:
        return {"game": self.game, "possession": self.possession, "way": self.way}


@dataclass(frozen=True)
class Selection:
    """What every view shares. Two that are the same have the same ``id``."""

    sport: str
    competition: str
    date: date
    """The day looked at, by the competition's own clock. It decides nothing that is worked out."""
    cutoff: datetime | None
    """What was known. None where the competition has no season here."""
    scenario: Scenario = field(default_factory=Scenario)
    turned: Turned | None = None
    draws: int = DRAWS
    seed: int = SEED

    def to_dict(self) -> dict:
        return {
            "sport": self.sport,
            "competition": self.competition,
            "date": self.date.isoformat(),
            "cutoff": self.cutoff and stamp(self.cutoff),
            "scenario": self.scenario.to_dict(),
            "turned": self.turned and self.turned.to_dict(),
            "draws": self.draws,
            "seed": self.seed,
        }

    @property
    def id(self) -> str:
        return digest(canonical(self.to_dict()))


@dataclass(frozen=True)
class World:
    """One selection worked out: the season as it was known, and as it would be instead."""

    selection: Selection
    place: Place
    season: Season
    projection: object
    before: object | None
    """The season as it happened, played out from there. None where it was refused."""
    after: object | None
    """The same with the scenario and the turned possession. ``before`` itself without them."""
    refused: str | None = None
    """Why there is nothing to show at this cutoff."""
    clash: str | None = None
    """Why what was put in cannot be, at this cutoff."""
    apart: tuple[str, ...] = ()
    """Games that were played and have no place in the season with what was put in."""

    @property
    def reading(self):
        """What was on record, through this thread's own connection to it."""
        return self.place.read(self.selection.cutoff, self.projection.record["watermarks"])

    @property
    def changed(self) -> bool:
        return self.after is not self.before

    @property
    def future(self):
        """What the views show: the season with what was put in."""
        if self.refused:
            raise Unsupported(self.refused)
        if self.clash:
            raise Unsupported(f"what was put in does not hold here: {self.clash}")
        return self.after

    @cached_property
    def comparison(self) -> SeasonComparison:
        return SeasonComparison(self.before, self.future)


class Making(Exception):
    """An answer that is still being worked out. ``done`` says how far it is."""

    def __init__(self, done: str):
        super().__init__(done)
        self.done = done


# The application.


class Application:
    """The places there are, what is kept of them, and every view.

    ``patience`` is how long an answer that takes long is waited for, in
    seconds, before ``Making`` is raised. None waits to the end. With a
    ``folder``, questions and scenarios are kept there by name. With
    ``editions``, the editions kept in that folder are what each new one
    is compared with. Nothing here writes one: ``Editions.keep`` does.
    ``frozen`` holds the frozen per-game player forecasts of a competition,
    by its key, to be shown beside its seasons. See ``frozen``. ``measured``
    is a file of what came of forecasts like these, in place of the one that
    comes with the package. See ``trust``. ``watch``
    is the folder of a watch, or its reader, whose predictions are shown as
    they were published; ``opener`` makes a place of one of its pins, so
    that one can be made again from the same input. See ``published``.
    """

    def __init__(
        self, places: Iterable[Place], *, folder: str | Path | None = None,
        patience: float | None = None, studies: str | Path | None = None,
        service: str | Path | None = None, editions: str | Path | None = None,
        frozen: Mapping | None = None, watch: object = None,
        opener: Callable[[Path], Place] | None = None, measured: str | Path | None = None,
    ):  # fmt: skip
        from .edition import Editions

        self.places = {p.key: p for p in places}
        self.measured = None
        if measured is not None:
            from .trust import read

            self.measured = read(measured)
        self.editions = None if editions is None else Editions(editions)
        self.frozen = dict(frozen or {})
        if isinstance(watch, (str, Path)):
            from .current import Watched

            watch = Watched(watch)
        self.watch, self.opener = watch, opener
        if extra := set(self.frozen) - set(self.places):
            raise ValueError(f"frozen forecasts of no competition here: {sorted(extra)}")
        if not self.places:
            raise ValueError("give at least one competition")
        self.patience, self.studies, self.service = patience, studies, service
        self.kept = Kept(folder)
        self._held: OrderedDict[tuple, Future] = OrderedDict()
        self._lock, self._jobs = threading.Lock(), {}
        self._days: dict[tuple, tuple[dict, dict]] = {}
        self._working = threading.local()

    # Selecting.

    def select(self, body: Mapping | None = None) -> Selection:
        """A whole selection from as much of one as is given.

        Where a possession is turned, what was known is what was known when
        it was over, and the cutoff becomes that.
        """
        body = {k: v for k, v in (body or {}).items() if v is not None}
        known = {
            "sport", "competition", "date", "cutoff", "scenario", "turned", "draws", "seed"
        }  # fmt: skip
        if extra := sorted(set(body) - known):
            raise ValueError(f"a selection has no {', '.join(extra)}")
        place = self._place(body.get("sport"), body.get("competition"))
        draws, seed = body.get("draws", DRAWS), body.get("seed", SEED)
        if type(draws) is not int or not 1 <= draws <= MOST:
            raise ValueError(f"draws is a whole number from 1 to {MOST:,}")
        if type(seed) is not int or seed < 0:
            raise ValueError("seed is a whole number, 0 or more")
        scenario = body.get("scenario") or Scenario()
        if not isinstance(scenario, Scenario):
            scenario = Scenario.from_dict(scenario)
        turned = body.get("turned")
        if turned is not None and not isinstance(turned, Turned):
            turned = Turned(**turned)
        day = body.get("date")
        day = date.fromisoformat(day) if isinstance(day, str) else day
        if place.open is None:
            if scenario or turned:
                raise Unsupported(place.lacks.get("season", "there is no season to change"))
            days = [g.starts.date() for g in place.played.values() if g.starts]
            return Selection(*place.key, day or min(days, default=date(2027, 1, 1)), None,
                             draws=draws, seed=seed)  # fmt: skip
        zone = ZoneInfo(place.records.competition.zone)
        if "cutoff" in body:
            cutoff = instant(body["cutoff"])
        elif day is not None:
            # What was known when the day was over.
            over = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=zone)
            cutoff = min(max(instant(over), place.start), place.end)
        else:
            cutoff = place.opening or place.end
        if not place.start <= cutoff <= place.end:
            raise Unsupported(
                f"{place.title} is on record from {stamp(place.start)} to {stamp(place.end)}"
            )
        if turned is not None:
            cutoff = self._turn(place, cutoff, turned).over
            day = None
        day = day or (cutoff - timedelta(microseconds=1)).astimezone(zone).date()
        return Selection(*place.key, day, cutoff, scenario, turned, draws, seed)

    def _place(self, sport: str | None, competition: str | None) -> Place:
        for key, place in self.places.items():
            if sport in (None, key[0]) and competition in (None, key[1]):
                return place
        raise KeyError(f"no {competition or 'competition'} of {sport or 'any sport'} is here")

    def place(self, selection: Selection) -> Place:
        return self.places[selection.sport, selection.competition]

    # Working it out, once for each selection.

    def _once(self, key: tuple, make: Callable):
        with self._lock:
            held = self._held.get(key)
            if first := held is None:
                held = self._held[key] = Future()
                for old in [k for k, f in self._held.items() if f.done()]:
                    if len(self._held) <= HELD:
                        break
                    del self._held[old]
            else:
                self._held.move_to_end(key)
        if first:
            try:
                held.set_result(make())
            except BaseException as why:
                with self._lock:
                    self._held.pop(key, None)
                held.set_exception(why)
        return held.result()

    def _job(self, key: tuple, make: Callable[[Callable[[str], None]], object]):
        """Something that takes long, in a thread of its own, and how far it is meanwhile.

        What one of these needs of another it waits for, however long
        that takes, and says how far the other is as its own.
        """
        with self._lock:
            if key not in self._jobs:
                done, said = Future(), ["beginning"]

                def work():
                    tell = self._working.tell = lambda text: said.__setitem__(0, text)
                    try:
                        done.set_result(make(tell))
                    except BaseException as why:
                        with self._lock:
                            self._jobs.pop(key, None)  # Asked again, it is tried again.
                        done.set_exception(why)  # Only now, as who waits may ask again at once.

                over = [k for k, (f, _) in self._jobs.items() if f.done()]
                # What a game was worth is soon found again from the day's, and a page is not.
                for old in sorted(over, key=lambda k: k[0] != "when"):
                    if len(self._jobs) < JOBS:
                        break
                    del self._jobs[old]
                self._jobs[key] = done, said
                threading.Thread(target=work, daemon=True).start()
            done, said = self._jobs[key]
        if tell := getattr(self._working, "tell", None):
            while not done.done():
                tell(said[0])
                wait([done], 0.2)
            return done.result()
        try:
            return done.result(self.patience)
        except TimeoutError:
            if done.done():
                raise
            raise Making(said[0]) from None

    def _known(self, place: Place, cutoff: datetime, draws: int, seed: int):
        """A cutoff projected as any projector would, with the season it was read from."""

        def make():
            projector = Projector(place.records, place.provider, draws=draws, seed=seed,
                                  partial=place.partial)  # fmt: skip
            made = projector.at(cutoff)
            season = place.read(cutoff, made.record["watermarks"]).season
            future = None if made.refused else projector.future(made)
            if future is not None:
                future.plan.warm()  # Before several threads read it.
            return made, season, future

        return self._once((place.key, "known", cutoff, draws, seed), make)

    def world(self, selection: Selection) -> World:
        return self._once(("world", selection.id), lambda: self._world(selection))

    def _world(self, selection: Selection) -> World:
        place, s = self.place(selection), selection
        if place.open is None or place.provider is None:
            what = "season" if place.open is None else "chances"
            raise Unsupported(place.lacks.get(what, f"no {what} of this competition are here"))
        made, season, before = self._known(place, s.cutoff, s.draws, s.seed)
        world = World(s, place, season, made, before, before, made.refused)
        if before is None or not (s.scenario or s.turned):
            return world
        apart: tuple[str, ...] = ()
        try:
            after = before
            if s.turned:
                turn = self._turn(place, s.cutoff, s.turned)
                after = self._went(before, turn, turn.ways[s.turned.way])
            if s.scenario:
                provider = s.scenario.chances(after.plan.provider)
                after, apart = rewritten(after, s.scenario.apply(after.season), provider=provider)
        except (Unsupported, ValueError, KeyError) as why:
            text = str(why.args[0] if isinstance(why, KeyError) and why.args else why)
            return replace(world, after=None, clash=text)
        after.plan.warm()
        return replace(world, after=after, apart=apart)

    # One possession.

    def _follow(self, place: Place, reading, f, provider):
        """A game action by action with its chances, as far as was known."""
        actions = current(place.versions(reading, f.id))
        if not actions:
            raise Unsupported("no action of this game is on record")
        return followed(place.rules, _plays(provider, reading.season, f), actions)

    def _beforehand(self, place: Place, season: Season, f):
        """The chances a finished game is followed with: as they were learned when it began.

        Neither its own end nor anything later has a part in them.
        """
        if f.starts is not None:
            season = place.read(min(max(f.starts, place.start), season.cutoff)).season
        if f.id in season._by_id and season.fixture(f.id).result is not None:
            season = _reopened(season, f.id)
        return place.chances(season)

    def _turn(self, place: Place, cutoff: datetime, turned: Turned) -> "Turn":
        """What was known when a possession was over, and all that could have come of it.

        It is the state the game was in when it began that is played on
        from, as it was told then.
        """
        made = self._turned(place, cutoff, turned.game, turned.possession)
        if turned.way not in made.ways:
            raise ValueError(
                f"{turned.way!r} could not have come next. These could: {', '.join(made.ways)}"
            )
        return made

    def _turned(self, place: Place, cutoff: datetime, game: str, possession: int) -> "Turn":
        key = (place.key, "turn", cutoff, game, possession)
        return self._once(key, lambda: self._turning(place, cutoff, game, possession))

    def _turning(self, place: Place, cutoff: datetime, game: str, possession: int) -> "Turn":
        reading = place.read(cutoff)
        f = reading.season.fixture(game)
        versions = place.versions(reading, f.id)
        if not versions:
            raise Unsupported("no action of this game is on record")
        told: dict = {}
        for a in versions:
            told[a.name] = min(told.get(a.name, a.available_at), a.available_at)
        _, held = _possession(place.rules, current(versions), possession)
        over = max(told[a.name] for a in held)
        # Again as it was told then: a later correction may have changed what came before.
        reading = place.read(over)
        season = reading.season
        actions = current(place.versions(reading, f.id))
        unit, held = _possession(place.rules, actions, possession)
        # Its end may have been told together with this. No other end may rest on it.
        provider = place.chances(_reopened(season, f.id))
        policy = _plays(provider, season, season.fixture(f.id))
        prior = [a for a in actions if a.sequence < held[0].sequence]
        last = prior[-1] if prior else None
        state = policy.begin(place.rules, prior) if prior else place.rules.initial()
        if unit.side is not None and state.phase == "live":
            # It was this side's possession. Who would have it is not among what is turned.
            state, last = replace(state, possession=unit.side), None
        after = [a for a in actions if a.sequence <= held[-1].sequence]
        ended = policy.begin(place.rules, after)
        nexts = prospects(place.rules, policy, state, last)
        return Turn(
            game=f.id, possession=possession, over=over, held=tuple(held), state=state,
            ended=ended, ways={p.label: p for p in nexts}, happened=policy.law(ended, held[-1]),
            stood=policy.law(state, last), provider=provider, last=last,
        )  # fmt: skip

    def _went(self, before, turn: "Turn", way):
        """The season with a game going on from another end of one of its possessions."""
        season, plan = _reopened(before.season, turn.game), before.plan
        return refresh(before, season, provider=turn.provider,
                       live={**plan.live, turn.game: way.law},
                       play=[id for id in plan.play if id != turn.game], partial=plan.partial)[0]  # fmt: skip

    # Back from a chance to what made it.

    def _noons(self, place: Place, cutoff: datetime) -> list[datetime]:
        """Noon of every day there is, by the competition's clock, up to a cutoff."""
        zone, found = ZoneInfo(place.records.competition.zone), []
        day = place.start.astimezone(zone).date()
        while True:
            noon = instant(datetime.combine(day, datetime.min.time(), tzinfo=zone)
                           + timedelta(hours=12))  # fmt: skip
            if noon > cutoff:
                return found
            if noon >= place.start:
                found.append(noon)
            day += timedelta(days=1)

    def _course(self, place: Place, noons: Iterable[datetime], draws: int, seed: int, *,
                why: bool) -> list[dict]:  # fmt: skip
        """Some days running: the chances at noon and, with ``why``, what moved them since.

        A day rests on nothing that was known later, so the days are kept
        and more are added as others are asked for. What moved them takes
        far longer than the chances, so it is worked out only if asked.
        """
        noons, key = list(noons), (place.key, draws, seed)
        with self._lock:
            days, moved = self._days.setdefault(key, ({}, {}))

        def make(tell):
            # One projector for them all, since most of a day is as it was the day before.
            projector = Projector(place.records, place.provider, draws=draws, seed=seed, keep=2,
                                  partial=place.partial)  # fmt: skip
            last, ready = None, lambda n: noons[n] in days and (not why or noons[n] in moved)
            for n, noon in enumerate(noons):
                if ready(n) and (n + 1 == len(noons) or ready(n + 1)):
                    continue  # Neither it nor what it is needed for is still to be worked out.
                tell(f"day {n + 1} of {len(noons)}")
                if last is None and why:
                    good = [t for t in noons[:n] if "refused" not in days[t]]
                    last = projector.future(projector.at(good[-1])) if good else None
                made = projector.at(noon)
                if made.refused:
                    days[noon] = {"at": stamp(noon), "refused": made.refused}
                    moved[noon] = {}
                    continue
                future = projector.future(made)
                days[noon] = {"at": stamp(noon), "chances": _points(future, _main(future))}
                # The first of those asked for has nothing here to be set against.
                if why and last is not None and noon not in moved:
                    moved[noon] = {"from": stamp(last.season.cutoff),
                                   "steps": self._moved(place, last, future)}  # fmt: skip
                last = future
            return [{**days[t], **(moved.get(t, {}) if why and n else {})}
                    for n, t in enumerate(noons)]  # fmt: skip

        if not noons:
            return []
        return self._job((place.key, "course", noons[0], noons[-1], draws, seed, why), make)

    def _since(self, world: World, back: int | None = None, *, why: bool = True) -> list[dict]:
        """The way to a world from so many days back, or from the start: each noon, and the rest."""
        s, place = world.selection, world.place
        noons = self._noons(place, s.cutoff)
        if back is not None:
            noons = noons[-back - 1 :]
        course = self._course(place, noons, s.draws, s.seed, why=why)
        last = next((d for d in reversed(course) if "refused" not in d), None)
        if last is None or world.before is None:
            return course
        rest = {"at": stamp(s.cutoff), "from": last["at"],
                "chances": _points(world.before, _main(world.before))}  # fmt: skip
        if why:
            made = self._known(place, instant(last["at"]), s.draws, s.seed)[2]
            key = ("rest", place.key, last["at"], s.cutoff, s.draws, s.seed)
            marks = world.projection.record["watermarks"]
            rest["steps"] = self._once(key, lambda: self._moved(place, made, world.before, marks))
        return [*course, rest]

    def _moved(self, place: Place, before, after, watermarks=None) -> list[dict]:
        """What moved the chances between two times, with every result told in between."""
        told = place.records.results(before.season, after.season, watermarks)
        return causes(before, after, place.provider, told)

    def _when(self, world: World, fixture: str) -> list[dict]:
        """The day on which a game's result first came in, with what moved the chances on it.

        The first game asked for of a day waits for all that moved it.
        """
        s = world.selection
        key = ("when", world.place.key, s.cutoff, s.draws, s.seed, fixture)
        return self._job(key, lambda tell: self._whenever(world, fixture))

    def _whenever(self, world: World, fixture: str) -> list[dict]:
        s, place = world.selection, world.place
        noons = self._noons(place, s.cutoff)
        first = place.records.results(place.read(place.start).season, world.season,
                                      world.projection.record["watermarks"], only=fixture)  # fmt: skip
        if not first:
            return []  # It was known before anything here begins.
        # A noon between the end of its play list and its result has it settled already.
        # One that nobody had listed by then has none.
        settled = lambda t: (f := place.read(t).season._by_id.get(fixture)) and f.result  # noqa: E731
        k = next((k for k, t in enumerate(noons) if t >= first[0].at), None)
        if (last := len(noons) if k is None else k) and settled(noons[last - 1]):
            k = last - 1
        if k is None:
            return self._since(world, 0)[-1:]  # After the last noon there was.
        first = k - 1
        while first > 0 and self._known(place, noons[first], s.draws, s.seed)[0].refused:
            first -= 1
        return self._course(place, noons[max(first, 0) : k + 1], s.draws, s.seed, why=True)[-1:]

    def allows(self, name: str, selection: Selection) -> None:
        """Refuses a view, or a page as ``page/name``, that may not be shown. All may be here."""

    def answer(self, view: str, selection: Selection, **asked) -> dict:
        """One view of a selection, with the simulation it rests on, as plain data."""
        from . import views

        make = views.VIEWS.get(view)
        if make is None:
            raise KeyError(f"there is no view called {view!r}")
        self.allows(view, selection)
        body = {"view": view, "selection": selection.to_dict(), "selection_id": selection.id}
        place = self.place(selection)
        if place.open is not None and place.provider is not None:
            world = self.world(selection)
            body |= {
                "season": world.season.id,
                "before": world.before and world.before.id,
                "simulation": world.after and world.after.id,
                "changed": world.changed,
                "refused": world.refused,
                "clash": world.clash,
                "apart": list(world.apart),
            }
        body["data"] = make(self, selection, **asked)
        return json.loads(json.dumps(body, allow_nan=False))


@dataclass(frozen=True)
class Turn:
    """A possession, what came of it, and everything else that could have."""

    game: str
    possession: int
    over: datetime
    held: tuple
    """What was done in it."""
    state: object
    """Where the game stood when it began, and how it might have ended from there."""
    ended: object
    ways: Mapping[str, object]
    happened: object
    stood: object
    provider: object
    """The chances as they were learned without this game's end, whether that was known or not."""
    last: object = None
    """The action its other ends were told after, where one counts."""


def _reopened(season: Season, id: str) -> Season:
    """The same season with one game under way and nothing said of how it ended.

    Every other game stands as it was known. It is what the chances
    are learned from where a game is to end another way than it did.
    """
    f = season.fixture(id)
    if f.status == "in_progress":
        return season
    again = replace(f, status="in_progress", result=None, disputed="")
    held = tuple(again if x.id == id else x for x in season.fixtures)
    return replace(season, fixtures=held)


def _possession(rules, actions, number: int) -> tuple:
    """A possession of a game and the actions put down to it."""
    if "possession" not in units(rules, actions).levels:
        raise Unsupported(f"a game of {rules.sport.key} is not taken by possessions here")
    found = shares(rules, actions)
    if type(number) is not int or not 1 <= number <= len(found):
        raise ValueError(f"the game had {len(found)} possessions by then. Give one of those")
    unit, held = next(x for x in found if x[0].number == number)
    if not held:
        raise Unsupported("nothing was done in this possession")
    return unit, held


def _main(future) -> list[str]:
    """The questions every chance here is followed by: the title, and the field where there is one."""
    asked = list(_asked(future, future.competition.ids[0]))
    return [a for a in ("champion", _field(future.competition)) if a in asked] or asked[:1]


def _points(future, main) -> dict:
    """Every team's chance of each, or None where a tie leaves it open in every season."""
    found = {}
    for t in future.competition.ids:
        events = _asked(future, t)
        found[t] = {w: _share(future, events[w])[0] for w in main}
    return found


def causes(before, after, provider, told=()) -> list[dict]:
    """What moved every chance from one projection to a later one, a piece at a time.

    The results and corrections between them come first, as on the
    season's page, where ``told`` has every one that was told in between
    as ``Records.results`` gives them. Then each game under way: what it has done so far to
    the season, put in one after another. What is left comes last. The
    parts add up to the whole change.
    """
    main = _main(after)
    steps = _steps(before, after, provider, main, told)["steps"]
    plan, season = after.plan, after.season
    under = sorted((season.fixture(id) for id in plan.live), key=lambda f: (f.starts, f.id))
    if not under:
        return steps
    rest = steps.pop() if steps and steps[-1]["kind"] == "other" else {"by": {}, "news": {}}
    events = {w: {t: _asked(after, t)[w] for t in after.competition.ids} for w in main}

    def told(future):
        return {w: {t: _share(future, e) for t, e in held.items()} for w, held in events.items()}

    laws = {f.id: before.plan.live.get(f.id) or plan.provider.law(_matchup(season, f))
            for f in under}  # fmt: skip
    how = dict(provider=plan.provider, play=plan.play, partial=plan.partial)
    last = refresh(after, season, live=laws, **how)[0]
    was, left = told(last), {w: {t: r[0] for t, r in h.items()} for w, h in rest["by"].items()}
    for f in under:
        laws = {**laws, f.id: plan.live[f.id]}
        last = refresh(last, season, live=laws, **how)[0]
        now = told(last)
        step = {"fixture": f.id, "kind": "live", **_effects(was, now, now, None)}
        for w, held in step["by"].items():
            for t, row in held.items():
                own = left.setdefault(w, {})
                own[t] = own.get(t, 0.0) - row[0]
        steps.append(step)
        was = now
    by = {w: {t: [x, 0.0, None, None, None] for t, x in h.items() if abs(x) >= 5e-7}
          for w, h in left.items()}  # fmt: skip
    if any(by.values()):
        steps.append({"fixture": None, "kind": "other", "by": by, "news": rest.get("news", {})})
    return steps


def _matchup(season: Season, f) -> Matchup:
    level = season.competition.draws and f.stage == REGULAR
    return Matchup(*f.sides, f.stage, f.neutral, level, f.starts, f.id)


# What is kept by name.


class Kept:
    """Questions and scenarios by name, in one file of a folder, or in memory without one."""

    def __init__(self, folder: str | Path | None = None):
        self.path = None if folder is None else Path(folder) / "kept.json"
        self._lock = threading.Lock()
        self.body: dict = {"format": FORMAT, "questions": {}, "scenarios": {}}
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists():
                self.body = json.loads(self.path.read_text(encoding="utf-8"))
                if self.body.get("format") != FORMAT:
                    raise ValueError(f"{self.path} is of another format")

    def put(self, kind: str, name: str, body: Mapping | None) -> None:
        """Keep something under a name, or forget it with None. A name in use is not taken over."""
        name = identifier(name)
        with self._lock:
            held = dict(self.body[kind])
            if body is None:
                if held.pop(name, None) is None:
                    raise KeyError(f"nothing is kept as {name!r}")
            elif name in held and held[name] != body:
                raise ValueError(f"{name!r} is something else already. Forget that one first")
            else:
                held[name] = json.loads(canonical(body))
            made = {**self.body, kind: held}
            if self.path is not None:
                _write(self.path, (canonical(made) + "\n").encode())
            self.body = made


__all__ = [
    "Application", "Kept", "Making", "Place", "Selection", "Turn", "Turned", "World", "causes",
]  # fmt: skip
