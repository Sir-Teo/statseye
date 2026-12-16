"""What surrounded a game that had not begun: rest, travel, form, opponents and who could play.

    told = season.context("0022600400", lines=lines, reports=reports, places=places)
    told.side("CLE").rest_hours          # Said(value=47.5, basis="archive", known_at=...)
    told.side("CLE").travel_km.why       # why it is missing
    told.side("CLE").person("1628378").status

Every field is a ``Said``: a value with how it is known, who said it and
when it arrived, or no value and the reason why. Nothing missing is read
as zero, and a player nobody reported on is not taken to be available.

A context is read at its season's cutoff. A line, a report or a roster
that arrived later is left out and counted under ``withheld``. A game
that had begun by then is refused, since its own result would be among
what is read. These are descriptions. No forecast here uses them.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from math import asin, cos, radians, sin, sqrt
from zoneinfo import ZoneInfo

from ..core import canonical, digest, identifier, instant, stamp
from .future import Unsupported

EARTH = 6371.0088
"""Kilometers, the mean radius that the distance between two places uses."""


@dataclass(frozen=True, slots=True)
class Said:
    """One thing known of a game, or why it is not known."""

    value: object = None
    why: str = ""
    """Why there is no value. Empty where there is one."""
    basis: str = ""
    """How it is known: the weakest basis among what it was worked out from."""
    sources: tuple[str, ...] = ()
    known_at: datetime | None = None
    """When the last of what it needs arrived. None where the source does not say."""
    note: str = ""

    def __post_init__(self):
        if (self.value is None) != bool(self.why):
            raise ValueError("say a value, or why there is none")

    def __bool__(self):
        raise TypeError("ask for .value, which is None where nothing is known")

    def to_dict(self) -> dict:
        value = self.value
        return {
            "value": stamp(value) if isinstance(value, datetime) else value,
            "why": self.why,
            "basis": self.basis,
            "sources": list(self.sources),
            "known_at": None if self.known_at is None else stamp(self.known_at),
            "note": self.note,
        }


def missing(why: str) -> Said:
    return Said(why=why)


@dataclass(frozen=True, slots=True)
class Place:
    """Where games are played. Coordinates are in degrees, north and east above zero."""

    id: str
    latitude: float | None = None
    longitude: float | None = None
    surface: str | None = None
    source: str = "supplied"

    def __post_init__(self):
        identifier(self.id)
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("give both coordinates or neither")
        if self.latitude is not None and not (
            -90 <= self.latitude <= 90 and -180 <= self.longitude <= 180
        ):
            raise ValueError("a latitude is from -90 to 90 and a longitude from -180 to 180")

    def distance(self, other: "Place") -> float | None:
        """Kilometers along the surface between two places, or None without coordinates."""
        if self.latitude is None or other.latitude is None:
            return None
        a, b = radians(self.latitude), radians(other.latitude)
        across = radians(other.longitude - self.longitude)
        h = sin((b - a) / 2) ** 2 + cos(a) * cos(b) * sin(across / 2) ** 2
        return 2 * EARTH * asin(min(1.0, sqrt(h)))


@dataclass(frozen=True, slots=True, kw_only=True)
class Line:
    """What one participant did in one game: time played, and any counts.

    ``team`` and ``event`` are the season's own IDs. ``participant`` is the source's.
    """

    participant: str
    team: str
    event: str
    seconds: float | None
    """None where a source does not say, or in a sport without a clock."""
    known_at: datetime
    source: str
    started: bool | None = None
    basis: str = "recorded"
    counts: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self):
        if self.seconds is not None and not self.seconds >= 0:
            raise ValueError("time played is not below zero")
        object.__setattr__(self, "known_at", instant(self.known_at))


@dataclass(frozen=True, slots=True, kw_only=True)
class Report:
    """What a source said of a participant's availability for one game.

    ``team`` and ``event`` are the season's own IDs. ``participant`` is the source's.
    """

    participant: str
    team: str
    event: str
    status: str
    known_at: datetime
    source: str
    reason: str = ""
    basis: str = "recorded"

    def __post_init__(self):
        identifier(self.status)
        object.__setattr__(self, "known_at", instant(self.known_at))


PERSON = (
    "role", "member_since", "status", "seconds_last", "seconds_window", "seconds_each",
    "games_played", "starts",
)  # fmt: skip
SIDE = (
    "last_played", "rest_hours", "rest_days", "games_window", "away_run", "travel_km",
    "won_share", "margin_each", "opponents_won_share",
)  # fmt: skip


class _Fields:
    """Reads a field by its name, as ``side.rest_hours``."""

    fields: Mapping[str, Said]

    def __getattr__(self, name: str) -> Said:
        if name.startswith("_") or name == "fields" or name not in self.fields:
            raise AttributeError(name)
        return self.fields[name]

    @property
    def missing(self) -> dict[str, str]:
        """The fields with no value, and why each has none."""
        return {name: said.why for name, said in self.fields.items() if said.value is None}


@dataclass(frozen=True, eq=False)
class Person(_Fields):
    """One participant before a game."""

    id: str
    fields: Mapping[str, Said]

    def to_dict(self) -> dict:
        return {"id": self.id, **{name: said.to_dict() for name, said in self.fields.items()}}


@dataclass(frozen=True, eq=False)
class Side(_Fields):
    """One team before a game."""

    team: str
    opponent: str
    home: bool
    fields: Mapping[str, Said]
    people: tuple[Person, ...]
    listed: Said
    """How many people are on record for the team, or why nobody is."""

    def person(self, id: str) -> Person:
        for person in self.people:
            if person.id == id:
                return person
        raise KeyError(f"{id!r} is not on record for {self.team}")

    def to_dict(self) -> dict:
        return {
            "team": self.team,
            "opponent": self.opponent,
            "home": self.home,
            "fields": {name: said.to_dict() for name, said in self.fields.items()},
            "listed": self.listed.to_dict(),
            "people": [person.to_dict() for person in self.people],
        }


@dataclass(frozen=True, eq=False)
class Context:
    """Both sides of one game to come, as everything stood at a cutoff."""

    season_id: str
    fixture: str
    starts: datetime
    cutoff: datetime
    days: int
    sides: Mapping[str, Side]
    surface: Said
    withheld: Mapping[str, int]
    """What was passed in and not used: what arrived after the cutoff, and ``elsewhere``,
    what is of a game this season does not list. Not part of ``id``."""

    def side(self, name: str) -> Side:
        """A side by ``home``, ``away`` or its team."""
        for way, side in self.sides.items():
            if name in (way, side.team):
                return side
        raise KeyError(f"{name!r} does not play in {self.fixture}")

    def edge(self, name: str) -> Said:
        """A number of the home side's less the away side's, where both are known."""
        home, away = (self.sides[way].fields[name] for way in ("home", "away"))
        for side, said in (("home", home), ("away", away)):
            if said.value is None:
                return missing(f"the {side} side's is missing: {said.why}")
        if isinstance(home.value, (str, datetime)):
            raise TypeError(f"{name} is not a number")
        return _from(home.value - away.value, (home, away))

    def to_dict(self) -> dict:
        return {
            "season_id": self.season_id,
            "fixture": self.fixture,
            "starts": stamp(self.starts),
            "cutoff": stamp(self.cutoff),
            "days": self.days,
            "surface": self.surface.to_dict(),
            "sides": {way: side.to_dict() for way, side in self.sides.items()},
        }

    @cached_property
    def id(self) -> str:
        """Names everything said here. What arrived after the cutoff does not change it."""
        return digest(canonical(self.to_dict()))


def _from(value, parts, *, note: str = "") -> Said:
    """A value worked out from others: the weakest basis of them, and the last to arrive."""
    from .season.snapshot import BASES

    parts = list(parts)
    order = (*BASES, "supplied")
    bases = [p.basis for p in parts if p.basis]
    times = [p.known_at for p in parts]
    sources = [s for p in parts for s in getattr(p, "sources", None) or (p.source,)]
    return Said(
        value,
        basis=max(bases, key=order.index) if bases else "",
        sources=tuple(sorted(set(sources))),
        known_at=max(times) if times and None not in times else None,
        note=note,
    )


class _Reader:
    """Everything of one season by its cutoff, for the sides of one fixture."""

    def __init__(self, season, fixture, places, lines, reports, reading, days):
        self.season, self.fixture, self.days = season, fixture, days
        self.cutoff, self.places = season.cutoff, places
        self.zone = ZoneInfo(season.competition.zone)
        self.reading = reading
        self.lines = [x for x in lines if x.known_at <= self.cutoff]
        self.reports = [x for x in reports if x.known_at <= self.cutoff]
        listed = {f.id for f in season.fixtures}
        self.elsewhere = sum(x.event not in listed for x in (*self.lines, *self.reports))

    def who(self, thing) -> str:
        """The registry's name for a source's participant, or the source's own without one."""
        if self.reading is None:
            return thing.participant
        from .identity import Ref

        return self.reading.identity(Ref(thing.source, "participant", thing.participant))

    def games(self, team: str) -> list:
        """A team's games before this one that were played, or are to be, oldest first."""
        found = [
            f
            for f in self.season.fixtures
            if team in f.sides and f.id != self.fixture.id and f.starts is not None
            and f.starts < self.fixture.starts and f.status not in ("canceled", "postponed")
        ]  # fmt: skip
        return sorted(found, key=lambda f: (f.starts, f.id))

    def day(self, when: datetime) -> date:
        return when.astimezone(self.zone).date()

    def place(self, fixture) -> Place | None:
        """Where a game is: by the game, else by its home team unless it is on neither floor."""
        found = self.places.get(fixture.id)
        return found or (None if fixture.neutral else self.places.get(fixture.home))

    def side(self, team: str, other: str) -> Side:
        games, fixture = self.games(team), self.fixture
        undated = [
            f.id for f in self.season.fixtures
            if team in f.sides and f.starts is None and f.remaining and f.status != "postponed"
        ]  # fmt: skip
        fields = {}
        if undated:
            gap = missing(f"{undated[0]} has no date, so it is not known what came before")
            fields |= dict.fromkeys(
                ("last_played", "rest_hours", "rest_days", "games_window", "away_run"), gap
            )
        elif not games:
            none = missing("no earlier game is listed this season")
            fields |= dict.fromkeys(("last_played", "rest_hours", "rest_days"), none)
            fields["games_window"] = _from(0, [fixture])
            fields["away_run"] = _from(0, [fixture])
        else:
            last = games[-1]
            planned = "" if last.status == "settled" else f"if {last.id} is played as listed"
            both = [last, fixture]
            fields["last_played"] = _from(last.starts, [last], note=planned)
            fields["rest_hours"] = _from(
                (fixture.starts - last.starts).total_seconds() / 3600, both, note=planned
            )
            fields["rest_days"] = _from(
                (self.day(fixture.starts) - self.day(last.starts)).days - 1, both, note=planned
            )
            since = fixture.starts - timedelta(days=self.days)
            recent = [f for f in games if f.starts >= since]
            fields["games_window"] = _from(len(recent), [*recent, fixture])
            run = 0
            for f in reversed(games):
                if f.home == team or f.neutral:
                    break
                run += 1
            fields["away_run"] = _from(run, [*games[len(games) - run :], fixture])
        fields["travel_km"] = self.travel(games, undated)
        fields |= self.form(team)
        fields["opponents_won_share"] = self.opposition(team)
        people, listed = self.people(team, games)
        return Side(team, other, fixture.home == team, {n: fields[n] for n in SIDE}, people, listed)

    def travel(self, games, undated) -> Said:
        if undated or not games:
            return missing("no earlier game is known to have come before")
        here, there = self.place(self.fixture), self.place(games[-1])
        if here is None or there is None:
            lacks = self.fixture if here is None else games[-1]
            return missing(f"no place is given for {lacks.id}")
        far = here.distance(there)
        if far is None:
            return missing(f"{(here if here.latitude is None else there).id} has no coordinates")
        both = _from(far, [games[-1], self.fixture])
        # Who supplies a place does not say since when it was known.
        return Said(
            far,
            basis="supplied",
            sources=tuple(sorted({*both.sources, here.source, there.source})),
            note="from the last game's place straight to this one's",
        )

    def settled(self, team: str) -> list:
        return [f for f in self.season.settled if team in f.sides]

    def form(self, team: str) -> dict[str, Said]:
        held = self.settled(team)
        if not held:
            none = missing("no game of its own is settled")
            return {"won_share": none, "margin_each": none}
        way = lambda f: 1 if f.home == team else -1  # noqa: E731
        share = sum((1 + f.result.winner * way(f)) / 2 for f in held) / len(held)
        told = {"won_share": _from(share, held, note=f"{len(held)} games, a draw as half")}
        if any(f.result.margin is None for f in held):
            told["margin_each"] = missing("a settled game has no score")
        else:
            mean = sum(f.result.margin * way(f) for f in held) / len(held)
            told["margin_each"] = _from(mean, held, note=f"{len(held)} games")
        return told

    def opposition(self, team: str) -> Said:
        """How the opponents met so far have done in their games against anyone else."""
        shares, used = [], []
        for f in self.settled(team):
            rival = f.away if f.home == team else f.home
            rest = [g for g in self.settled(rival) if team not in g.sides]
            if rest:
                won = [(1 + g.result.winner * (1 if g.home == rival else -1)) / 2 for g in rest]
                shares.append(sum(won) / len(won))
                used += rest
        if not shares:
            return missing("no opponent so far has a settled game against anyone else")
        return _from(
            sum(shares) / len(shares), used,
            note=f"over {len(shares)} games, without the opponents' games against this team",
        )  # fmt: skip

    def people(self, team: str, games) -> tuple[tuple[Person, ...], Said]:
        members: dict[str, object] = {}
        if self.reading is not None:
            for m in self.reading.roster(team, self.fixture.starts):
                members.setdefault(m.participant, m)
            kind, where = "a roster of the registry", ("registry",)
        else:
            members = dict.fromkeys(self.season.rosters.get(team, ()))
            kind, where = "the season's rosters", ("season",)
        named = {self.who(r) for r in self.reports if r.team == team and r.event == self.fixture.id}
        everyone = sorted({*members, *named})
        if members:
            listed = Said(len(members), basis="recorded", sources=where, note=kind)
        else:
            listed = missing("no roster of it is on record at the cutoff")
        held = [x for x in self.lines if x.team == team]
        return tuple(self.person(p, team, members, games, held) for p in everyone), listed

    def person(self, id: str, team: str, members, games, held) -> Person:
        member = members.get(id)
        role = since = missing(
            "no membership of it is on record" if member is None else "the source gives none"
        )
        if member is not None:
            told = dict(basis="recorded", sources=member.sources, known_at=None)
            since = Said(member.start, **told)
            if member.role:
                role = Said(member.role, **told)
        fields = {"role": role, "member_since": since, "status": self.status(id, team)}
        fields |= self.workload(id, team, member, games, held)
        return Person(id, {name: fields[name] for name in PERSON})

    def status(self, id: str, team: str) -> Said:
        """The last word of each source on this game. Two sources apart are not one word."""
        last: dict[str, Report] = {}
        for r in sorted(self.reports, key=lambda r: r.known_at):
            if r.event == self.fixture.id and r.team == team and self.who(r) == id:
                before = last.get(r.source)
                if before is not None and before.known_at == r.known_at:
                    if before.status != r.status:
                        return missing(f"{r.source} says two things of one time")
                last[r.source] = r
        if not last:
            return missing("no report for this game had arrived")
        if len({r.status for r in last.values()}) > 1:
            told = ", ".join(f"{s} says {r.status}" for s, r in sorted(last.items()))
            return missing(f"the sources differ: {told}")
        words = sorted({r.reason for r in last.values() if r.reason})
        return _from(next(iter(last.values())).status, last.values(), note="; ".join(words))

    def workload(self, id: str, team: str, member, games, held) -> dict[str, Said]:
        """Time played before this game. A game with no lines at all is a gap, not a rest."""
        names = ("seconds_last", "seconds_window", "seconds_each", "games_played", "starts")
        over = [f for f in games if f.status == "settled"]
        late = [f.id for f in games if f.status != "settled"]
        if not over:
            return dict.fromkeys(names, missing("no earlier game of the team is settled"))
        by_game: dict[str, list[Line]] = {}
        for line in held:
            by_game.setdefault(line.event, []).append(line)
        found = {}
        since = self.fixture.starts - timedelta(days=self.days)
        elsewhere = sorted({x.team for x in self.lines if self.who(x) == id} - {team})

        def gap(span) -> str:
            bare = [f.id for f in span if f.id not in by_game]
            if bare:
                return f"no lines are held for {bare[0]}" + (
                    f" and {len(bare) - 1} more" if len(bare) > 1 else ""
                )
            if any(x.seconds is None for f in span for x in by_game[f.id] if self.who(x) == id):
                return "a line does not say how long it played"
            if elsewhere:
                return f"it also has lines for {elsewhere[0]}, whose games are not counted here"
            first = min((f.starts for f in span), default=None)
            if member is not None and first is not None and member.start > first:
                return "it joined the team after the first of these games"
            return ""

        note = f"before {late[0]}, which is still to be played" if late else ""

        def mine(span) -> list[Line]:
            return [x for f in span for x in by_game[f.id] if self.who(x) == id]

        for name, span in (
            ("seconds_last", over[-1:]),
            ("seconds_window", [f for f in over if f.starts >= since]),
        ):
            why = gap(span)
            every = [x for f in span for x in by_game.get(f.id, ())]
            found[name] = (
                missing(why)
                if why
                else _from(float(sum(x.seconds for x in mine(span))), every or over, note=note)
            )
        why = gap(over)
        if why:
            found |= dict.fromkeys(names[2:], missing(why))
            return found
        every = [x for f in over for x in by_game[f.id]]
        own = [x for x in mine(over) if x.seconds > 0]
        found["games_played"] = _from(len(own), every, note=f"of {len(over)} by the team")
        found["seconds_each"] = (
            _from(sum(x.seconds for x in own) / len(own), every, note="in games it played")
            if own
            else missing("it has not played")
        )
        if any(x.started is None for x in own):
            found["starts"] = missing("the lines do not say who started")
        else:
            found["starts"] = _from(sum(x.started for x in own), every)
        return found


def context(
    season,
    fixture: str,
    *,
    places: Mapping[str, Place] | None = None,
    lines: Iterable[Line] = (),
    reports: Iterable[Report] = (),
    reading=None,
    days: int = 7,
) -> Context:
    """Both sides of a game to come, from what had arrived by a season's cutoff.

    ``places`` says where games are, by fixture or by home team.
    ``lines`` and ``reports`` are in any order, and any that arrived
    after the cutoff are left out. ``reading`` is an identity registry
    read no later than the season. Without one, people are those of
    ``season.rosters``, by the names the lines and reports use.
    ``days`` is the length of the window that recent games are counted in.
    """
    held, lines, reports = season.fixture(fixture), list(lines), list(reports)
    if None in held.sides:
        raise Unsupported(f"{fixture}: it is not known who plays")
    if held.starts is None:
        raise Unsupported(f"{fixture} has no date")
    if held.status in ("settled", "in_progress") or held.starts <= season.cutoff:
        raise Unsupported(f"{fixture} had begun by the cutoff. Freeze the season before it")
    if held.status in ("canceled", "unresolved"):
        raise Unsupported(f"{fixture} is {held.status}")
    if reading is not None and reading.cutoff > season.cutoff:
        raise ValueError("who is who was read at a later time than the season")
    if type(days) is not int or days < 1:
        raise ValueError("days is a whole number above zero")
    read = _Reader(season, held, places or {}, lines, reports, reading, days)
    place = read.place(held)
    if place is None:
        surface = missing("no place is given for it")
    elif place.surface is None:
        surface = missing(f"{place.id} has no surface given")
    else:
        surface = Said(place.surface, basis="supplied", sources=(place.source,))
    return Context(
        season_id=season.id,
        fixture=fixture,
        starts=held.starts,
        cutoff=season.cutoff,
        days=days,
        sides={
            "home": read.side(held.home, held.away),
            "away": read.side(held.away, held.home),
        },
        surface=surface,
        withheld={
            "lines": len(lines) - len(read.lines),
            "reports": len(reports) - len(read.reports),
            "elsewhere": read.elsewhere,
        },
    )


def lines(lineups, teams: Mapping[str, str], *, known_at, source: str, basis="recorded"):
    """Each player's time in one game, and whether they started it, from its lineups.

    ``teams`` gives the team of each side. Lineups that disagree with
    their own play list are refused: see ``lineups.faults``.
    """
    if not lineups.sound:
        raise ValueError(f"{lineups.event.event_id}: {lineups.faults[0].reason}")
    seconds, found = lineups.seconds(), []
    for side in ("home", "away"):
        stints = lineups.of(side)
        first = set(stints[0].players) if stints else set()
        for player in lineups.players(side):
            found.append(
                Line(
                    participant=player, team=teams[side], event=lineups.event.event_id,
                    seconds=seconds[player], started=player in first, known_at=known_at,
                    source=source, basis=basis,
                )
            )  # fmt: skip
    return found


__all__ = [
    "Context", "Line", "Person", "Place", "Report", "Said", "Side", "context", "lines",
]  # fmt: skip
