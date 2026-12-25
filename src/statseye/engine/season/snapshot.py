"""A competition as it stood at one instant: what was settled, what was left, what was unclear.

A ``Season`` is frozen. It is made from what each source had said by a
cutoff, and from what was known by then of who is who. Nothing in it
changes when more is learned: a later reading is another season.

    season = engine.season("nba", "2027", as_of=cutoff)
    print(season.audit())
    season.table()

Nothing is made up to complete it. A fixture two sources disagree on, or
one whose start has passed with nothing heard since, is ``unresolved``
and says why, and a team short of the games it owes is listed. These
keep a projection from being made until someone says what to assume.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cached_property
from typing import NamedTuple
from zoneinfo import ZoneInfo

from ...core import canonical, digest, identifier, instant, stamp
from ..future import EventKey, Unsupported
from .competition import REGULAR, Competition

STATUSES = (
    "settled",
    "in_progress",
    "upcoming",
    "postponed",
    "canceled",
    "unresolved",
    "conditional",
)
BASES = ("recorded", "reported", "estimated", "archive", "hypothetical", "synthetic")
"""How it is known that something was known by the cutoff, strongest first.

The first three are the ledger's own. ``archive`` is a file put together
later, which cannot say what was known when. ``hypothetical`` is a
change someone asked for, and ``synthetic`` a made-up example.
"""
EARLY = ("retired", "defaulted", "walkover")
CLOSE = timedelta(hours=18)
"""Two unlinked games of the same teams that start this near each other may be one."""


@dataclass(frozen=True, slots=True)
class Result:
    """How a fixture ended, from its home side. Scores are None where only the winner is known."""

    winner: int
    """1 the home side, -1 the away side, 0 a draw."""
    home: int | None = None
    away: int | None = None
    how: str = ""
    """``retired``, ``defaulted`` or ``walkover`` where the loser could not go on or start."""

    def __post_init__(self):
        if self.how not in ("", *EARLY):
            raise ValueError(f"how a game ended early is one of {EARLY}")
        if self.how and not self.winner:
            raise ValueError("a side that could not go on has lost")
        if self.how == "walkover" and self.home is not None:
            raise ValueError("a walkover has no score")
        if self.winner not in (-1, 0, 1):
            raise ValueError("winner is 1, 0 or -1, from the home side")
        if (self.home is None) != (self.away is None):
            raise ValueError("give both scores or neither")
        if self.home is not None:
            if any(type(v) is not int or v < 0 for v in (self.home, self.away)):
                raise ValueError("a score is a nonnegative integer")
            ahead = (self.home > self.away) - (self.home < self.away)
            if ahead and ahead != self.winner and not self.how:
                raise ValueError("the side ahead at the end has won")

    @classmethod
    def score(cls, home: int, away: int) -> "Result":
        return cls((home > away) - (home < away), home, away)

    @property
    def margin(self) -> int | None:
        return None if self.home is None else self.home - self.away

    def turned(self) -> "Result":
        """The same result with the sides the other way round."""
        return Result(-self.winner, self.away, self.home, self.how)

    def to_dict(self) -> dict:
        told = {"winner": self.winner, "home": self.home, "away": self.away}
        return {**told, "how": self.how} if self.how else told


@dataclass(frozen=True, slots=True, kw_only=True)
class Listing:
    """One source's account of one fixture by a cutoff, in the source's own identifiers.

    ``status`` is the ledger's: ``scheduled``, ``postponed``,
    ``cancelled``, ``started`` or ``final``. A side not yet known is None.
    ``counts`` is False for a game played outside the standings.
    """

    source: str
    id: str
    home: str | None
    away: str | None
    starts: datetime | None = None
    status: str = "scheduled"
    result: Result | None = None
    neutral: bool = False
    stage: str = REGULAR
    counts: bool = True
    conditional: bool = False
    """Played only if something else makes it necessary."""
    basis: str = "recorded"
    known_at: datetime | None = None
    """When the last of what this listing says arrived."""
    revision: int = 1
    doubt: str = ""
    """What the source says against its own account of how it ended."""

    def __post_init__(self):
        identifier(self.source)
        identifier(self.id)
        if self.status not in ("scheduled", "postponed", "cancelled", "started", "final"):
            raise ValueError(f"unknown status {self.status!r}")
        if self.basis not in BASES:
            raise ValueError(f"basis is one of {BASES}")
        for name in ("starts", "known_at"):
            if getattr(self, name) is not None:
                object.__setattr__(self, name, instant(getattr(self, name)))


@dataclass(frozen=True, slots=True)
class Fixture:
    """One game of the season, once, whatever sources list it."""

    id: str
    """Stable through a new date. The event's identity, or its first source's ID."""
    stage: str
    home: str | None
    away: str | None
    status: str
    starts: datetime | None = None
    neutral: bool = False
    counts: bool = True
    result: Result | None = None
    basis: str = "recorded"
    sources: tuple[str, ...] = ()
    known_at: datetime | None = None
    notes: tuple[str, ...] = ()
    listed: tuple[tuple[str, str], ...] = field(default=(), compare=False, repr=False)
    """Each source's own ID for it. Not part of what the season says."""
    disputed: str = ""
    """Why its score is in doubt though its winner is not, where no result says better."""

    @property
    def sides(self) -> tuple[str | None, str | None]:
        return self.home, self.away

    @property
    def remaining(self) -> bool:
        """Whether it is still to be played or finished, as far as is known."""
        return self.status not in ("settled", "canceled")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "stage": self.stage,
            "home": self.home,
            "away": self.away,
            "status": self.status,
            "starts": None if self.starts is None else stamp(self.starts),
            "neutral": self.neutral,
            "counts": self.counts,
            "result": None if self.result is None else self.result.to_dict(),
            "basis": self.basis,
            "sources": list(self.sources),
            "notes": list(self.notes),
            **({"disputed": self.disputed} if self.disputed else {}),
        }


class Given(NamedTuple):
    """Points of the table that no game gave: taken from a team, or brought into the season."""

    team: str
    points: int
    """Below nothing where they were taken away."""
    known_at: datetime | None = None
    """From when it is known. None for what was known before the season began."""

    def to_dict(self) -> dict:
        return {"team": self.team, "points": self.points,
                "known_at": self.known_at and stamp(self.known_at)}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Row:
    """One team's settled record in the regular stage."""

    team: str
    won: int = 0
    drew: int = 0
    lost: int = 0
    scored: int | None = 0
    conceded: int | None = 0
    """None once a result without a score is counted."""
    given: int = 0
    """Points that no game gave, which count with those of the games. See ``Given``."""

    @property
    def played(self) -> int:
        return self.won + self.drew + self.lost

    @property
    def margin(self) -> int | None:
        return None if self.scored is None else self.scored - self.conceded

    def points(self, worth: Sequence[int]) -> int:
        return self.won * worth[0] + self.drew * worth[1] + self.lost * worth[2] + self.given

    def to_dict(self) -> dict:
        return {
            "team": self.team,
            "won": self.won,
            "drew": self.drew,
            "lost": self.lost,
            "scored": self.scored,
            "conceded": self.conceded,
            **({"given": self.given} if self.given else {}),
        }


@dataclass(frozen=True)
class SeasonAudit:
    """What a season holds and what is missing from it, the largest gaps first."""

    competition: str
    season: str
    cutoff: datetime
    snapshot_id: str
    statuses: Mapping[str, int]
    """Fixtures of the regular stage that count, by status."""
    expected: int | None
    """How many there should be."""
    short: Mapping[str, int]
    """Teams listed for fewer games than they owe, with how many are missing."""
    over: Mapping[str, int]
    """Teams listed for more, with how many."""
    unresolved: Mapping[str, tuple[str, ...]]
    in_progress: tuple[str, ...]
    postponed: tuple[str, ...]
    notes: Mapping[str, tuple[str, ...]]
    """What was said of fixtures that are otherwise settled or still to come."""
    bases: Mapping[str, int]
    """How it is known that each remaining fixture was scheduled by the cutoff."""
    outside: Mapping[str, int]
    """Fixtures that do not count in the standings, by stage."""
    names: Mapping[str, str] = field(default_factory=dict)
    """What each team is called, where that is not its ID."""

    @property
    def prospective(self) -> bool:
        """Whether every remaining fixture is known to have been scheduled by the cutoff."""
        return set(self.bases) <= {"recorded", "reported"}

    @property
    def blocks(self) -> tuple[str, ...]:
        """Why a projection is refused until someone says what to assume."""
        found = []
        if self.short:
            found.append(
                f"{sum(self.short.values())} team-games are owed and not listed, for "
                f"{len(self.short)} teams. No fixture is made up for them"
            )
        if self.over:
            found.append(f"{len(self.over)} teams are listed for more games than they owe")
        if self.unresolved:
            found.append(f"{len(self.unresolved)} fixtures are unresolved")
        if self.in_progress:
            found.append(
                f"{len(self.in_progress)} fixtures are under way and need a forecast from "
                "where they stand"
            )
        return tuple(found)

    @property
    def ready(self) -> bool:
        return not self.blocks

    def to_dict(self) -> dict:
        return {
            "competition": self.competition,
            "season": self.season,
            "cutoff": stamp(self.cutoff),
            "snapshot_id": self.snapshot_id,
            "statuses": dict(self.statuses),
            "expected": self.expected,
            "short": dict(self.short),
            "over": dict(self.over),
            "unresolved": {k: list(v) for k, v in self.unresolved.items()},
            "in_progress": list(self.in_progress),
            "postponed": list(self.postponed),
            "notes": {k: list(v) for k, v in self.notes.items()},
            "bases": dict(self.bases),
            "outside": dict(self.outside),
            "prospective": self.prospective,
            "ready": self.ready,
            "blocks": list(self.blocks),
        }

    def __str__(self):
        held = sum(self.statuses.values())
        called = lambda team: self.names.get(team, team)  # noqa: E731
        lines = [
            f"{self.competition} {self.season} at {stamp(self.cutoff)} · {self.snapshot_id[:12]}",
            f"  {held} fixtures of {self.expected if self.expected is not None else '?'}: "
            + ", ".join(f"{n} {name}" for name, n in self.statuses.items()),
        ]
        lines += [f"  blocked: {why}" for why in self.blocks]
        lines += _some(f"    {called(t)}: {n} owed and not listed" for t, n in self.short.items())
        lines += _some(f"    {called(t)}: {n} more than owed" for t, n in self.over.items())
        lines += _some(f"    {name}: {'; '.join(why)}" for name, why in self.unresolved.items())
        lines += _some(f"    under way: {name}" for name in self.in_progress)
        lines += _some(f"  postponed with no new date: {name}" for name in self.postponed)
        lines += _some(f"  {name}: {'; '.join(why)}" for name, why in self.notes.items())
        if not self.prospective:
            kinds = ", ".join(f"{n} {basis}" for basis, n in self.bases.items())
            lines.append(
                f"  the remaining schedule is not known to have been known by then ({kinds})"
            )
        for stage, n in self.outside.items():
            lines.append(f"  outside the standings: {n} {stage}")
        return "\n".join(lines)


def _some(lines: Iterable[str], most: int = 10) -> list[str]:
    """The first lines of a list, and how many more there are. ``to_dict`` has them all."""
    lines = list(lines)
    rest = len(lines) - most
    return lines if rest <= 0 else [*lines[:most], f"    and {rest} more like it"]


def _reconcile(
    competition: Competition,
    listings: Sequence[Listing],
    cutoff: datetime,
    name: str,
    team,
) -> Fixture:
    """One fixture from every listing of it, the preferred source's first."""
    first = listings[0]
    teams = set(competition.ids)
    sides = [
        tuple(None if s is None else team(x.source, s) for s in (x.home, x.away)) for x in listings
    ]
    notes: list[str] = []
    trouble: list[str] = []
    home, away = sides[0]
    for raw, side in zip((first.home, first.away), (home, away), strict=True):
        if side is not None and side not in teams:
            trouble.append(f"{first.source} names {raw!r}, which stands for none of the teams")
    if home is not None and home == away:
        trouble.append("both sides are the same team")
    unsided: list[str] = []
    results: list[tuple[str, Result]] = []
    # An account its own source contradicts counts only where no other says how it ended.
    sure = any(x.result is not None and not x.doubt for x in listings)
    doubted = [f"{x.source}: {x.doubt}" for x in listings if x.doubt]
    notes += doubted
    for listing, pair in zip(listings, sides, strict=True):
        way = "same" if pair == (home, away) else "reversed" if pair == (away, home) else "unknown"
        if way == "reversed":
            notes.append(f"{listing.source} lists the sides the other way round")
        elif way == "unknown" and not trouble:
            if None in pair or not set(pair) <= teams:
                notes.append(f"{listing.source} does not say which side is which")
            else:
                trouble.append(f"{listing.source} gives it other teams")
        if listing.result is None or (listing.doubt and sure):
            continue
        if way == "unknown":
            unsided.append(f"{listing.source} gives a result with the sides unknown")
            continue
        results.append(
            (listing.source, listing.result.turned() if way == "reversed" else listing.result)
        )
    # A result nobody can place leaves the game open, unless another source settles it.
    (notes if results else trouble).extend(unsided)
    result = results[0][1] if results else None
    for source, other in results[1:]:
        scored = result.home is not None and other.home is not None
        if other.winner != result.winner or (scored and other != result):
            trouble.append(f"{results[0][0]} and {source} give different results")
        elif result.home is None:
            result = other
    if result is not None and result.winner == 0 and not competition.draws:
        trouble.append("a level result, in a competition without draws")
    starts = next((x.starts for x in listings if x.starts is not None), None)
    said = first.status
    if any(x.status != said for x in listings[1:]) and result is None:
        others = sorted({x.status for x in listings[1:]} - {said})
        notes.append(f"{first.source} has it {said}, and another source {', '.join(others)}")
        # One source seeing it under way outranks another that has not heard.
        if "started" in others and said == "scheduled":
            said = "started"
    if trouble:
        status, result = "unresolved", None
    elif result is not None:
        status = "settled"
        if said in ("postponed", "cancelled"):
            status, result = "unresolved", None
            trouble.append(f"{first.source} has it {said} and it has a result")
    elif said == "cancelled":
        status = "canceled"
    elif said == "postponed":
        status = "postponed"
    elif home is None or away is None or all(x.conditional for x in listings):
        status = "conditional"
    elif said == "started":
        status = "in_progress"
    elif said == "final":
        status = "unresolved"
        trouble.append(f"{first.source} has it over, with no result that stands")
    elif starts is not None and starts <= cutoff:
        status = "unresolved"
        trouble.append("its start has passed, with nothing heard since")
    else:
        status = "upcoming"
        if starts is None:
            notes.append("it has no date")
    known = [x.known_at for x in listings if x.known_at is not None]
    return Fixture(
        id=name,
        stage=first.stage,
        home=home,
        away=away,
        status=status,
        starts=starts,
        neutral=first.neutral,
        counts=first.counts,
        result=result,
        # What a source recorded at the time is evidence, whatever a weaker one adds.
        basis=min((x.basis for x in listings), key=BASES.index),
        sources=tuple(dict.fromkeys(x.source for x in listings)),
        known_at=max(known, default=None),
        notes=tuple(dict.fromkeys(trouble + notes)),
        listed=tuple((x.source, x.id) for x in listings),
        disputed="; ".join(doubted) if status == "settled" and not sure else "",
    )


def _twins(fixtures: list[Fixture]) -> list[Fixture]:
    """Doubt games of the same two teams too near each other that nobody has linked."""
    held: dict[tuple, list[int]] = {}
    for i, fixture in enumerate(fixtures):
        if None not in fixture.sides and fixture.starts is not None:
            if fixture.status not in ("canceled", "postponed"):
                held.setdefault((fixture.stage, *sorted(fixture.sides)), []).append(i)
    for places in held.values():
        places.sort(key=lambda i: (fixtures[i].starts, fixtures[i].id))
        for a, b in zip(places, places[1:], strict=False):
            if fixtures[b].starts - fixtures[a].starts >= CLOSE:
                continue
            for mine, other in ((a, b), (b, a)):
                fixture = fixtures[mine]
                why = (
                    f"it may be the same game as {fixtures[other].id}: nothing links or parts them"
                )
                fixtures[mine] = replace(
                    fixture, status="unresolved", result=None, notes=(*fixture.notes, why)
                )
    return fixtures


def freeze(
    competition: Competition,
    listings: Iterable[Listing],
    cutoff,
    *,
    reading=None,
    origin: Mapping | None = None,
    rosters: Mapping[str, Sequence[str]] | None = None,
) -> "Season":
    """A season from what each source listed by a cutoff, in order of preference.

    ``reading`` is an identity registry read at the same cutoff. It says
    which source's names are which team and which games are one event.
    Without one a source's name is the team's ID, and two sources' games
    are one only when they carry one ID. ``origin`` describes the inputs.
    """
    cutoff = instant(cutoff)
    if reading is not None and reading.cutoff > cutoff:
        raise ValueError("who is who was read at a later time than the season")
    rank: dict[str, int] = {}
    grouped: dict[str, list[Listing]] = {}
    for listing in listings:
        if listing.known_at is not None and listing.known_at > cutoff:
            raise ValueError(f"{listing.source} {listing.id} was known only after the cutoff")
        rank.setdefault(listing.source, len(rank))
        event = listing.id
        if reading is not None:
            from ..identity import Ref

            key = EventKey(competition.sport, competition.key, competition.season, listing.id)
            event = reading.identity(Ref.event(listing.source, key))
        grouped.setdefault(event, []).append(listing)

    def team(source, name):
        if reading is None:
            return name
        from ..identity import Ref

        return reading.identity(Ref(source, "participant", name))

    # The preferred source's name for the game, which a new date does not change.
    held = [sorted(group, key=lambda x: (rank[x.source], x.id)) for group in grouped.values()]
    used = Counter(group[0].id for group in held)
    fixtures = []
    for group in sorted(held, key=lambda g: (g[0].id, g[0].source)):
        first = group[0]
        name = first.id if used[first.id] == 1 else f"{first.source}:{first.id}"
        fixtures.append(_reconcile(competition, group, cutoff, name, team))
    return Season(
        competition,
        cutoff,
        tuple(_twins(fixtures)),
        origin={
            **(origin or {}),
            **({} if reading is None else {"identity": reading.id}),
        },
        rosters=rosters or {},
    )


@dataclass(frozen=True, eq=False)
class Season:
    """One competition at one cutoff. Make one with ``freeze`` or ``Engine.season``."""

    competition: Competition
    cutoff: datetime
    fixtures: tuple[Fixture, ...]
    origin: Mapping = field(default_factory=dict)
    """What it was read from: sources, watermarks, modes and digests."""
    rosters: Mapping[str, Sequence[str]] = field(default_factory=dict)
    """Each team's players at the cutoff, where memberships were on record."""
    provider: object | None = None
    """The matchup provider ``simulate`` uses when it is given none."""
    changes: tuple[Mapping, ...] = ()
    """What a scenario altered, in order. Empty for the season as it was."""
    given: tuple[Given, ...] = ()
    """Points taken or given that were known by the cutoff. They count in the table alone, so
    never between two teams, and say nothing of who is good."""

    def __post_init__(self):
        object.__setattr__(self, "cutoff", instant(self.cutoff))
        fixtures = tuple(sorted(self.fixtures, key=lambda f: f.id))
        if len({f.id for f in fixtures}) != len(fixtures):
            raise ValueError("two fixtures have one ID")
        teams = set(self.competition.ids)
        given = tuple(Given(*g) for g in self.given)
        object.__setattr__(self, "given", given)
        if any(g.team not in teams for g in given):
            raise ValueError("points were given to somebody who is not one of the teams")
        if any(g.known_at is not None and g.known_at > self.cutoff for g in given):
            raise ValueError("points were given only after the cutoff")
        for f in fixtures:
            if f.status not in STATUSES:
                raise ValueError(f"unknown status {f.status!r}")
            if (f.status == "settled") != (f.result is not None):
                raise ValueError(f"{f.id}: a settled fixture has a result, and no other does")
            if f.status != "unresolved" and not {s for s in f.sides if s is not None} <= teams:
                raise ValueError(f"{f.id}: not between two of the teams")
        object.__setattr__(self, "fixtures", fixtures)

    @cached_property
    def id(self) -> str:
        """Names what this season says. It does not move with a ledger's watermark.

        Two readings of one cutoff that say the same of every fixture,
        roster and rule have one ID, whatever was stored in between.
        """
        body = {
            "format": 1,
            "competition": self.competition.id,
            "cutoff": stamp(self.cutoff),
            "fixtures": [f.to_dict() for f in self.fixtures],
            "rosters": {t: sorted(r) for t, r in sorted(self.rosters.items())},
            "changes": [dict(c) for c in self.changes],
            **self._told_given(),
        }
        return digest(canonical(body))

    def _told_given(self) -> dict:
        """For what is kept of a season. One where there are none is told as it always was."""
        return {"given": [g.to_dict() for g in self.given]} if self.given else {}

    def __repr__(self):
        c = self.competition
        return f"Season({c.key} {c.season} at {stamp(self.cutoff)}, {self.id[:12]})"

    def fixture(self, id: str) -> Fixture:
        found = self._by_id.get(id)
        if found is None:
            raise KeyError(f"no fixture {id!r}")
        return found

    @cached_property
    def _by_id(self) -> dict[str, Fixture]:
        return {f.id: f for f in self.fixtures}

    @cached_property
    def regular(self) -> tuple[Fixture, ...]:
        """The fixtures the table is made from."""
        return tuple(f for f in self.fixtures if f.stage == REGULAR and f.counts)

    @cached_property
    def remaining(self) -> tuple[Fixture, ...]:
        """Fixtures of the regular stage not yet settled, by date and then ID."""
        left = [f for f in self.regular if f.remaining]
        return tuple(sorted(left, key=lambda f: (f.starts is None, f.starts or self.cutoff, f.id)))

    def coming(self, team: str) -> tuple[Fixture, ...]:
        """A team's games of the regular stage not yet settled, in the order they start.

        Refused where that is not known. A postponed game may still have its old date, which
        says nothing of when it is played.
        """
        name = self.competition.team(team).name
        left = tuple(f for f in self.remaining if team in f.sides)
        for f in left:
            if f.status == "unresolved":
                why, more = "has no result on record", ""
            elif f.starts is None or (f.status == "postponed" and f.starts <= self.cutoff):
                why, more = "has no start time", ". A scenario that moves it gives it one"
            else:
                continue
            raise Unsupported(
                f"{f.id} {why}, so which games of {name} come next is not known{more}"
            )
        return left

    @cached_property
    def settled(self) -> tuple[Fixture, ...]:
        return tuple(f for f in self.regular if f.status == "settled")

    def after(self, stage: str) -> tuple[Fixture, ...]:
        """A later stage's fixtures, by date."""
        held = [f for f in self.fixtures if f.stage == stage]
        return tuple(sorted(held, key=lambda f: (f.starts is None, f.starts or self.cutoff, f.id)))

    def day(self, fixture: Fixture):
        """The calendar day of a fixture where the competition is held."""
        if fixture.starts is None:
            return None
        return fixture.starts.astimezone(ZoneInfo(self.competition.zone)).date()

    def table(self) -> dict[str, Row]:
        """Each team's record from the settled results, each counted once.

        In the order of the teams' IDs. ``standings`` orders it by the
        competition's own rules.
        """
        held = {team: [0, 0, 0, 0, 0, True] for team in self.competition.ids}
        for f in self.settled:
            for team, way in ((f.home, 1), (f.away, -1)):
                row = held[team]
                row[1 - f.result.winner * way] += 1
                if f.result.home is None:
                    row[5] = False
                else:
                    row[3] += f.result.home if way > 0 else f.result.away
                    row[4] += f.result.away if way > 0 else f.result.home
        given = Counter()
        for g in self.given:
            given[g.team] += g.points
        return {
            team: Row(team, *row[:3], *(row[3:5] if row[5] else (None, None)), given[team])
            for team, row in held.items()
        }

    def standings(self):
        """The table as it stands, ordered by the competition's rules, each rank explained."""
        from .ranking import Table, rank

        if self.competition.ranking is None:
            raise Unsupported(self.competition.capabilities()["ranking"]["why"])
        return rank(self.competition, Table.of(self.competition, self.settled, self.given))

    def simulate(
        self,
        draws: int = 10_000,
        *,
        seed: int = 0,
        provider=None,
        exact: bool = False,
        live: Mapping | None = None,
        play: Iterable[str] = (),
        partial: bool = False,
        batch: int | None = None,
        workers: int = 1,
    ):
        """The rest of the season, played out ``draws`` times, or in every way it can go.

        Refused while ``audit().blocks`` holds something, unless it is
        answered here. ``live`` gives each game under way its chance from
        where it stands. ``play`` names unresolved fixtures to play as if
        they were still to come. ``partial`` leaves out games that are
        owed and listed nowhere. Each is kept with the answer.
        ``batch`` and ``workers`` change the time it takes and nothing else.
        """
        from .outlook import SeasonFuture
        from .providers import Law
        from .simulate import BATCH, Plan

        provider = self.provider if provider is None else provider
        if provider is None:
            raise Unsupported("say where the chances of each game come from: pass a provider")
        laws = {id: Law.of(value) for id, value in (live or {}).items()}
        plan = Plan(self, provider, int(seed), laws, tuple(play), partial)
        return SeasonFuture.made(plan, draws, exact=exact, batch=batch or BATCH, workers=workers)

    def scenario(
        self,
        *,
        force: Mapping | None = None,
        unavailable: Iterable[str] | Mapping[str, str] = (),
        duration_games: int | None = None,
        move: Mapping | None = None,
        cancel: Iterable[str] = (),
        withdrawn: Iterable[str] = (),
        counterfactual: bool = False,
    ) -> "Season":
        """This season with something changed, to be simulated beside it.

        ``force`` names who wins a game still to come, None for a draw,
        or gives its whole ``Result``. ``unavailable`` takes players out,
        of every game left and the rounds after, or of their team's next
        ``duration_games``, one under way among them. That is refused
        where it is not known which games come next: see ``coming``.
        Somebody put out twice is out once. Their teams are read from
        the rosters, or given as a mapping. Only a provider told what a
        player is worth can play such a season. ``move`` gives fixtures
        a new date and ``cancel`` calls them off. ``withdrawn`` takes
        entrants out of a knockout: whoever was to meet one goes through.

        A settled result is changed only with ``counterfactual=True``,
        which says that history is being rewritten. Every change is kept
        in ``changes``, and the season has an ID of its own.
        """
        held, changes = dict(self._by_id), list(self.changes)
        for id, winner in sorted((force or {}).items()):
            fixture = self.fixture(id)
            result = winner if isinstance(winner, Result) else self._won(fixture, winner)
            if result.winner == 0 and not (self.competition.draws and fixture.stage == REGULAR):
                raise ValueError(f"{id} does not end level")
            if fixture.status == "settled":
                if not counterfactual:
                    raise Unsupported(
                        f"{id} is settled. counterfactual=True says history is to be rewritten"
                    )
                held[id] = replace(fixture, result=result, basis="hypothetical")
            elif (
                not (fixture in self.regular or fixture.stage in self._stages)
                or not fixture.remaining
                or None in fixture.sides
            ):
                raise Unsupported(f"{id} is {fixture.status} and has no result to choose")
            changes.append(
                {
                    "change": "rewrite" if fixture.status == "settled" else "force",
                    "fixture": id,
                    "home": fixture.home,
                    "away": fixture.away,
                    "result": result.to_dict(),
                }
            )
        for id, starts in sorted((move or {}).items()):
            fixture = self.fixture(id)
            if fixture.status not in ("upcoming", "postponed"):
                raise Unsupported(f"{id} is {fixture.status} and cannot be moved")
            starts = instant(starts)
            if starts <= self.cutoff:
                raise ValueError(f"{id} cannot be moved to before the cutoff")
            held[id] = replace(fixture, starts=starts, status="upcoming", basis="hypothetical")
            changes.append({"change": "move", "fixture": id, "starts": stamp(starts)})
        for id in sorted(cancel):
            fixture = self.fixture(id)
            if not fixture.remaining:
                raise Unsupported(f"{id} is {fixture.status} and cannot be called off")
            held[id] = replace(fixture, status="canceled", basis="hypothetical")
            changes.append({"change": "cancel", "fixture": id})
        for name in sorted(withdrawn):
            changes.append({"change": "withdraw", "team": self._withdraw(name)})
        season = replace(self, fixtures=tuple(held.values()), changes=tuple(changes))
        who = dict(unavailable) if isinstance(unavailable, Mapping) else {}
        for player in [] if who else unavailable:
            teams = [t for t, players in self.rosters.items() if player in players]
            if len(teams) != 1:
                raise Unsupported(
                    f"{player} is on {len(teams)} rosters at the cutoff. Give a mapping to a team"
                )
            who[player] = teams[0]
        if not who and duration_games is not None:
            raise ValueError("duration_games is how long players are unavailable")
        for player, team in sorted(who.items()):
            team = self.competition.team(team).id
            games = [f for f in season.remaining if team in f.sides]
            if duration_games is not None:
                if not 1 <= duration_games <= len(games):
                    raise Unsupported(
                        f"{team} has {len(games)} games left in the table, not {duration_games}. "
                        "Leave duration_games out for the whole of what is left"
                    )
                games = season.coming(team)[:duration_games]
            changes.append(
                {
                    "change": "unavailable",
                    "player": player,
                    "team": team,
                    "fixtures": [f.id for f in games],
                    "later_rounds": duration_games is None,
                }
            )
        if len(changes) == len(self.changes):
            raise ValueError("say what to change")
        return replace(season, changes=tuple(changes))

    def context(self, fixture: str, **given):
        """What surrounds a game to come: rest, travel, form, opponents and who can play.

        Every field has a value with where it came from, or why it has
        none. See ``statseye.engine.context``.
        """
        from ..context import context

        return context(self, fixture, **given)

    @cached_property
    def _stages(self) -> frozenset[str]:
        """The stages the bracket's games are listed under."""
        bracket = self.competition.bracket
        return frozenset() if bracket is None else frozenset(t.stage for t in bracket.ties)

    def _withdraw(self, name: str) -> str:
        from .bracket import Entrant

        team, bracket = self.competition.team(name).id, self.competition.bracket
        entered = set()
        for tie in bracket.ties if bracket else ():
            entered |= {side.team for side in (tie.a, tie.b) if isinstance(side, Entrant)}
        if team not in entered:
            raise Unsupported("only an entrant of a drawn knockout can withdraw from it")
        for f in self.fixtures:
            if team not in f.sides or f.stage not in self._stages:
                continue
            if f.status == "in_progress":
                raise Unsupported(f"{f.id} is under way. Force its result instead")
            if f.status == "settled" and f.result.winner != (1 if f.home == team else -1):
                raise Unsupported(f"{team} is already out")
        return team

    def _won(self, fixture: Fixture, winner: str | None) -> Result:
        if winner is None:
            return Result(0)
        winner = self.competition.team(winner).id
        if winner not in fixture.sides:
            raise ValueError(f"{winner} does not play in {fixture.id}")
        return Result(1 if winner == fixture.home else -1)

    def certain(self, team: str, place: int):
        """What is proved about a team finishing in the first places of its group.

        ``clinched`` or ``eliminated`` whatever happens, or the wins that
        make it certain. No probability is used. See ``proof``.
        """
        from .proof import certain

        return certain(self, team, place)

    def combinations(self, team: str, place: int, fixtures: Iterable[str]) -> tuple[dict, ...]:
        """Every way some games can go, and whether a team is then certain of a place."""
        from .proof import combinations

        return combinations(self, team, place, list(fixtures))

    def guarantees(self, team: str, place: int, fixtures: Iterable[str]) -> tuple[dict, ...]:
        """The fewest results, of some games, that together make a team certain of a place."""
        from .proof import guarantees

        return guarantees(self, team, place, list(fixtures))

    def difficulty(self, provider=None) -> dict[str, dict]:
        """How hard each team's remaining games are, the hardest first.

        ``chance`` is how often the other teams of the competition would
        win, on average, if each stood in for this team in every game it
        has left. The team's own strength has no part in it.
        """
        from .providers import Matchup

        provider = self.provider if provider is None else provider
        if provider is None:
            raise Unsupported("say where the chances of each game come from: pass a provider")
        ids, known, found = self.competition.ids, {}, {}

        def stand_in(team, other, home, neutral):
            key = other, home, neutral
            if key not in known:
                known[key] = {
                    x: provider.chance(Matchup(x, other, REGULAR, neutral))
                    if home
                    else 1 - provider.chance(Matchup(other, x, REGULAR, neutral))
                    for x in ids
                    if x != other
                }
            return [p for x, p in known[key].items() if x != team]

        for team in ids:
            games = [f for f in self.remaining if team in f.sides and None not in f.sides]
            shares = []
            for f in games:
                home = f.home == team
                held = stand_in(team, f.away if home else f.home, home, f.neutral)
                shares.append(sum(held) / len(held))
            found[team] = {
                "games": len(games),
                "home": sum(f.home == team and not f.neutral for f in games),
                "chance": sum(shares) / len(shares) if shares else None,
            }
        return dict(
            sorted(found.items(), key=lambda kv: (kv[1]["chance"] is None, kv[1]["chance"], kv[0]))
        )

    def audit(self) -> SeasonAudit:
        """What this season holds, what is missing and what keeps it from being projected."""
        owed = self.competition.games
        listed: Counter = Counter()
        for f in self.regular:
            if f.status != "canceled":
                listed.update(s for s in f.sides if s is not None)
        gap = {t: owed - listed[t] for t in self.competition.ids} if owed is not None else {}
        canceled = Counter(
            s for f in self.regular if f.status == "canceled" for s in f.sides if s is not None
        )
        counts = Counter(f.status for f in self.regular)
        by = lambda status: {f.id: f.notes for f in self.regular if f.status == status}  # noqa: E731
        return SeasonAudit(
            competition=self.competition.key,
            season=self.competition.season,
            cutoff=self.cutoff,
            snapshot_id=self.id,
            statuses={s: counts[s] for s in STATUSES if counts[s]},
            expected=self.competition.total,
            # A game called off for good is no longer owed.
            short={t: n - canceled[t] for t, n in gap.items() if n - canceled[t] > 0},
            over={t: -n for t, n in gap.items() if n < 0},
            unresolved=by("unresolved"),
            in_progress=tuple(by("in_progress")),
            postponed=tuple(by("postponed")),
            notes={
                f.id: f.notes for f in self.regular if f.notes and f.status not in ("unresolved",)
            },
            bases=dict(Counter(f.basis for f in self.remaining)),
            outside=dict(
                Counter(f.stage for f in self.fixtures if f.stage != REGULAR or not f.counts)
            ),
            names={t.id: t.name for t in self.competition.teams if t.name != t.id},
        )

    def to_dict(self) -> dict:
        """The whole season as plain data. ``origin`` says where it came from, outside its ID."""
        return {
            "snapshot_id": self.id,
            "competition": self.competition.to_dict(),
            "cutoff": stamp(self.cutoff),
            "fixtures": [f.to_dict() for f in self.fixtures],
            "rosters": {t: sorted(r) for t, r in sorted(self.rosters.items())},
            "changes": [dict(c) for c in self.changes],
            **self._told_given(),
            "origin": dict(self.origin),
        }


__all__ = [
    "BASES",
    "STATUSES",
    "Fixture",
    "Listing",
    "Result",
    "Row",
    "Season",
    "SeasonAudit",
    "freeze",
]
