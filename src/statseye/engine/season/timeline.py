"""A season's projection kept up to date, with what each one rested on and why it moved.

    records = Records(nba(2027), [Source(ledger, scope, "espn", rules=BASKETBALL_RULES)])
    projector = Projector(records, provider, draws=20_000, store=Store("projections/nba-2027"))
    projector.at("2026-12-16T02:41:30Z")          # and at every later time there is news
    projector.history("CLE")                      # its title chance, each time
    projector.explain("CLE", since="2026-12-15T17:00:00Z")

Each projection goes the whole way: the recorded actions of the games
under way, where each stands, how each may end, the season around them,
the places, the title, and what moved since the one before.

It reads ledgers and writes to none. What it makes is simulated, and is
kept in a folder of its own, marked so. It asks no source for anything:
something else must put the news into the ledger. Asked for again at the
same times with the same watermarks it gives the same projections, so a
past night can be replayed from what was kept of it.

A projection is never rewritten. When a result or an action it rested on
is corrected later it is marked, and stays as it was. The mark names
every cause and says whether any changes where things stood, since a
source also corrects who took a rebound. Marks have times too: what was
known at some moment does not change with what is found out after it.
"""

import hashlib
import json
import os
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ...core import Scope, canonical, digest, instant, parse_json, stamp
from ..future import Unsupported
from ..grammar import Action, SportRules, current, refused
from .change import explain_changes
from .competition import REGULAR, Competition
from .feeds import Feed, Told, read_season
from .providers import Matchup
from .refresh import Reuse, refresh
from .simulate import Plan
from .snapshot import Fixture, Given, Result, Season

FORMAT = 2
MARK = "statseye simulated projections"
"""What a store says it is, so that nothing else is taken for one."""
UNUSABLE = (ValueError, LookupError, TypeError, ArithmeticError)
"""What evidence or chances that cannot be used raise. It is recorded as a refusal."""


# What was known.


@dataclass(frozen=True)
class Source:
    """One source in one ledger, read again at each projection as the ledger then is."""

    ledger: object
    scope: Scope
    source: str
    stage: Callable = lambda id, value: (REGULAR, True)
    rules: SportRules | None = None
    """With them its actions say which games are under way and where they stand."""
    actions: str | None = None
    """The source of the actions, where that is another."""
    plays: object | None = None
    """The ledger of the actions, where that is another, such as a follower's."""
    mode: str = "recorded"
    """``historical`` also reads what has a reported or an estimated time of arrival."""
    told: Told = field(init=False, default_factory=Told, compare=False, repr=False)

    def feed(self, watermarks=(None, None)) -> Feed:
        view, plays = (
            None if ledger is None else ledger.view(self.scope, mode=self.mode, watermark=mark)
            for ledger, mark in zip((self.ledger, self.plays), watermarks, strict=True)
        )
        return Feed(view, self.source, self.stage, self.rules, self.actions, plays, self.told)


@dataclass(frozen=True)
class Reading:
    """What was on record at a cutoff, when the ledgers stood at these watermarks."""

    season: Season
    feeds: tuple[Feed, ...]
    watermarks: tuple
    """Each source's and that of its actions, and last the identity registry's."""

    def actions(self, fixture: str) -> tuple[tuple[Action, ...], datetime | None, SportRules]:
        """A game's actions in order, when anything was last heard of it, and its rules.

        From the first source that has any. Polls that brought nothing
        new count as having heard, where they were recorded.
        """
        versions, feed, id = self.versions(fixture)
        if not versions:
            return (), None, None
        heard = [a.available_at for a in versions]
        if (looked := feed.heard(self.season.cutoff, id)) is not None:
            heard.append(looked)
        return tuple(current(versions)), max(heard), feed.rules

    def versions(self, fixture: str) -> tuple[tuple[Action, ...], Feed | None, str | None]:
        """All that was ever said of a game's actions, where from, and the game's ID there."""
        f, cutoff = self.season.fixture(fixture), self.season.cutoff
        for feed in self.feeds:
            id = dict(f.listed).get(feed.source)
            if feed.rules is None or id is None:
                continue
            versions = feed.history(cutoff, id)
            if not versions:
                continue
            if any(n.startswith(f"{feed.source} lists the sides the other") for n in f.notes):
                raise ValueError(f"{feed.source} has the sides of its actions the other way round")
            return tuple(versions), feed, id
        return (), None, None

    def board(self, fixture: str) -> Mapping | None:
        """What the source of a game's actions shows on its own scoreboard, where that is kept."""
        listed = dict(self.season.fixture(fixture).listed)
        for feed in self.feeds:
            id = listed.get(feed.source)
            if feed.rules is None or id is None or not feed.history(self.season.cutoff, id):
                continue
            last = feed.board(self.season.cutoff, id)
            return None if last is None or last.withdrawn else last.data
        return None


class Records:
    """Where a season is read from: its rules, its ledgers and who is who in them."""

    def __init__(self, competition: Competition, sources: Iterable[Source], *, identity=None,
                 given: Iterable[Given] = ()):  # fmt: skip
        self.competition, self.sources = competition, tuple(sources)
        self.identity = identity
        self.given = tuple(given)
        """Points no game gave, each told in a reading only from when it was known."""
        if not self.sources:
            raise ValueError("name at least one source")

    def _feeds(self, watermarks) -> tuple[tuple[Feed, ...], int | None]:
        if watermarks is None:
            watermarks = [*[(None, None)] * len(self.sources), None]
        *marks, who = watermarks
        if len(marks) != len(self.sources):
            raise ValueError("a watermark for each source, and one for the identity registry")
        feeds = tuple(s.feed(mark) for s, mark in zip(self.sources, marks, strict=True))
        if self.identity is not None and who is None:
            who = self.identity.ledger.watermark
        return feeds, who

    def watermarks(self, given=None) -> tuple:
        """Where the ledgers stand now, or at the watermarks given. No season is read."""
        feeds, who = self._feeds(given)
        return (*([v and v.watermark for v in (f.view, f.plays)] for f in feeds), who)

    def between(self, after, until) -> bool:
        """Whether any record there is now became available in this time, after the one and by the
        other. A ledger can hold what a cutoff does not reach yet: its watermark is no sign of it.
        """
        if self._given(after, until):
            return True
        feeds, _ = self._feeds(None)
        views = [v for f in feeds for v in (f.view, f.plays) if v is not None]
        asked = [(v.ledger, v.scope.key) for v in views]
        if self.identity is not None:
            asked.append((self.identity.ledger, None))
        when = stamp(_time(after)), stamp(_time(until))
        return any(
            ledger._db.execute(
                "SELECT 1 FROM facts WHERE (?1 IS NULL OR scope=?1) AND available>?2 "
                "AND available<=?3 LIMIT 1",
                (scope, *when),
            ).fetchone()
            for ledger, scope in asked
        )

    def _given(self, after, until) -> list[Given]:
        """The points no game gave that became known after the one time and by the other."""
        return [g for g in self.given if g.known_at is not None
                and (after is None or g.known_at > _time(after)) and g.known_at <= _time(until)]  # fmt: skip

    def untold(self, cutoff) -> frozenset[str]:
        """The games that are on record by a time and are not told of then. None are, here."""
        return frozenset()

    def arrived(self, after, until) -> list[tuple[datetime, str, int]]:
        """What a reading has that an earlier one had not: when each record became available, its
        kind and its revision. Each is given as a cutoff and watermarks, the earlier one or None.
        """
        asked, found = {}, []
        for n, source in enumerate(self.sources):
            for m, ledger in enumerate((source.ledger, source.plays)):
                if ledger is not None:
                    old = 0 if after is None else after[1][n][m]
                    asked[id(ledger), source.scope.key] = ledger, old, until[1][n][m]
        since = "" if after is None else stamp(_time(after[0]))
        for (_, scope), (ledger, old, new) in asked.items():
            found += ledger._db.execute(
                "SELECT available, kind, revision, event FROM facts WHERE scope=? AND available<=? "
                "AND batch<=? AND (available>? OR batch>?)",
                (scope, stamp(_time(until[0])), new, since, old),
            )
        untold = self.untold(until[0])
        points = [(g.known_at, "points", 1)
                  for g in self._given(None if after is None else after[0], until[0])]  # fmt: skip
        return sorted([(instant(a), k, n) for a, k, n, event in found if event not in untold]
                      + points)  # fmt: skip

    def read(self, cutoff, watermarks=None) -> Reading:
        """The season at a cutoff. With earlier watermarks, as it would have been read then."""
        marks = self.watermarks(watermarks)
        feeds, who = self._feeds(marks)
        season = read_season(self.competition, feeds, cutoff, identity=self.identity, mark=who)
        if self.given:
            known = tuple(g for g in self.given if g.known_at is None or g.known_at <= season.cutoff)
            season = replace(season, given=known)
        return Reading(season, feeds, marks)

    def results(self, before: Season, after: Season, watermarks=None, *,
                only: str | None = None) -> list["Word"]:  # fmt: skip
        """Every result that was told between two readings of a season, in the order it was told.

        Two readings show how a game stood at each, and nothing of what
        was said of it in between. Here a result that was corrected is
        told as often as it was told another way, each time with the
        game as it stood then, and so is one that was taken back. A
        game that no source lists any more has no result either, and has
        it again when it is listed again.

        Where a source gives a result, that is its word. What its play
        list came to some minutes before counts if it was the same, and
        is otherwise another account and no result that was corrected.
        """
        since, until = before.cutoff, after.cutoff
        marks = self.watermarks(watermarks)
        feeds, _ = self._feeds(marks)
        games = {f.id: f for f in (*before.fixtures, *after.fixtures)}
        owner = {x: f.id for s in (before, after) for f in s.fixtures for x in f.listed}
        held: dict[datetime, Season] = {}

        def reading(at: datetime) -> Season:
            if at not in held:
                held[at] = after if at == until else self.read(at, marks).season
            return held[at]

        for feed in feeds:
            for id, at in feed.relisted(since, until):
                if (feed.source, id) not in owner:
                    # One that came and went in between, or one source's listing of it, is in neither.
                    for f in reading(at).fixtures:
                        games.setdefault(f.id, f)
                        owner.update(dict.fromkeys(f.listed, f.id))
        # By each source's own name for it, also one that lists it at one end only.
        names: dict[str, dict[str, str]] = {}
        for (source, key), id in owner.items():
            names.setdefault(id, {})[source] = key
        # When each game may have been told another way, and what each source said then.
        told: dict[str, list[tuple[datetime, Result | None]]] = {}
        given: dict[str, datetime] = {}
        old: set[str] = set()
        listed: dict[str, set[datetime]] = {}
        for feed in feeds:
            named = None if only is None else names.get(only, {}).get(feed.source)
            if only is not None and named is None:
                continue
            for fact in feed.view.changes(until, kind="result", event_id=named):
                game = owner.get((feed.source, fact.event_id))
                if fact.source != feed.source or game is None:
                    continue
                if fact.available_at <= since:
                    old.add(game)
                    continue
                told.setdefault(game, []).append((fact.available_at, feed.claim(until, fact)))
                given[game] = min(fact.available_at, given.get(game, fact.available_at))
            for id, at in feed.relisted(since, until):
                if (game := owner.get((feed.source, id))) and only in (None, game):
                    listed.setdefault(game, set()).add(at)
            for id in feed.acted(since, until) if named is None else [named]:
                if game := owner.get((feed.source, id)):
                    told.setdefault(game, []).extend(feed.turns(since, until, id))
        found = []
        for id in {**told, **listed}:
            said = told.get(id, [])
            was, now = (s._by_id.get(id) for s in (before, after))
            last = was and was.result
            # Nearly always a game has one source, which says the same of it once and for all.
            first = min((t for t, r in said if r), default=None)
            # One that was off the schedule may have had a result, and has it when it is put back.
            back = id in old or (
                id in listed and not last
                and any(r for feed in feeds if (key := names[id].get(feed.source))
                        for _, r in feed.turns(_BEGINNING, since, key))
            )  # fmt: skip
            if first is None and not last and not back:
                continue  # Nobody has said that it is over.
            # A game that is put off or called off after all has no result while it is.
            again = {t for t in listed.get(id, ())
                     if last or back or (first is not None and t > first)}  # fmt: skip
            if (
                first is not None and now is not None and last is None and len(now.listed) == 1 and not again
                and {r for t, r in said if t >= first} == {now.result}
            ):  # fmt: skip
                found.append(Word(first, now))
                continue
            words, f = [], games[id]
            for at in sorted({t for t, _ in said} | again):
                listing = reading(at)._by_id.get(id)
                f = listing or replace(f, status="unresolved", result=None, disputed="")
                words.append(Word(at, f, listing is not None))
            if id in given:
                right = next((w.fixture.result for w in words if w.at == given[id]), None)
                early = [w for w in words if w.at < given[id]]
                while early and early[-1].fixture.result == right:
                    early.pop()
                words = words[len(early) :]
            for w in words:
                if w.fixture.result != last:
                    found.append(w)
                    last = w.fixture.result
        return sorted(found, key=lambda w: (w.at, w.fixture.starts or w.at, w.fixture.id))


_BEGINNING = datetime.min.replace(tzinfo=UTC)


class Word(NamedTuple):
    """A result as it was told at one time, with the game as it stood then."""

    at: datetime
    fixture: Fixture
    """Without a result where that had been taken back."""
    listed: bool = True
    """Whether any source had the game on its schedule then. If not, the season had no such game."""


# What is wrong with it.


@dataclass(frozen=True, slots=True)
class Limits:
    """How long may pass before silence is worth saying, in seconds."""

    quiet: float = 300.0
    """Since anything was heard of a game under way."""
    late: float = 4 * 3600.0
    """Since a game should have begun, before it can no longer be played as if still to come."""
    long: float = 5 * 3600.0
    """Since a game under way should have begun."""
    recheck: float = 3 * 86400.0
    """How long after a projection the actions it rested on are looked at again."""
    against: float = 86400.0
    """Since a game began, for its result to be held against its actions."""
    open: float = 0.02
    """The share of seasons a tie may leave without an answer. Any share is recorded."""


class Flag(NamedTuple):
    """One thing that makes a projection worth less than it looks."""

    kind: str
    """``quiet``, ``differs``, ``late``, ``overdue``, ``open``, ``unreadable`` or ``blocked``."""
    fixture: str | None
    why: str


# Keeping it.


class Store:
    """A folder of projections: a log that is only ever added to, and the seasons behind them.

    The log holds what each projection said and rested on, each line
    bound to the one before it. The simulated seasons themselves take
    room, so only the latest are kept, up to ``most`` bytes. One that is
    gone can be simulated again from what the log says.

    With ``reads`` nothing in the folder is changed, so that another
    program can look back on it while one is adding to it.
    """

    def __init__(self, folder: str | Path, *, most: int = 2**30, reads: bool = False):
        self.folder, self.most, self.reads = Path(folder), most, reads
        self._about, self._log = self.folder / "about.json", self.folder / "timeline.jsonl"
        self._held = self.folder / "seasons"
        if self._about.exists():
            ours = json.loads(self._about.read_text()).get("is") == MARK
        else:
            # A program killed while it made the folder leaves no more than these behind.
            begun = {self._held, _part(self._about)}
            there = set(self.folder.iterdir()) if self.folder.exists() else set()
            ours = there <= begun and not (self._held.exists() and any(self._held.iterdir()))
        if not ours:
            raise ValueError(f"{self.folder} holds something else, so nothing is written there")
        self._last = ""

    def about(self, body: Mapping) -> None:
        """Say what the folder holds, or check that it holds the same."""
        body = {"is": MARK, "format": FORMAT, **body}
        if self._about.exists():
            held = json.loads(self._about.read_text())
            if held != body:
                raise ValueError(
                    f"{self.folder} holds projections made another way: "
                    + ", ".join(sorted(k for k in body if held.get(k) != body[k]))
                )
            return
        self._writes()
        self._held.mkdir(parents=True, exist_ok=True)
        _write(self._about, (canonical(body) + "\n").encode())

    def lines(self) -> list[dict]:
        """Every entry of the log, in order. One cut short by a crash at the end is dropped.

        To one that only reads, that can be one still being written.
        """
        if not self._log.exists():
            return []
        raw = self._log.read_bytes()
        whole = raw[: raw.rfind(b"\n") + 1]
        if len(whole) != len(raw) and not self.reads:
            with self._log.open("r+b") as file:
                file.truncate(len(whole))
        found, last = [], ""
        for n, text in enumerate(whole.decode().splitlines(), 1):
            line = parse_json(text)
            body = {k: v for k, v in line.items() if k != "sum"}
            if line.get("after") != last or line.get("sum") != digest(canonical(body)):
                raise ValueError(f"line {n} of {self._log} is not what was written")
            last = line["sum"]
            found.append(line)
        self._last = last
        return found

    def _writes(self) -> None:
        if self.reads:
            raise Unsupported(f"{self.folder} was opened to be read only")

    def add(self, entry: Mapping) -> None:
        self._writes()
        body = {**entry, "after": self._last}
        line = {**body, "sum": digest(canonical(body))}
        with self._log.open("ab") as file:
            file.write((canonical(line) + "\n").encode())
            file.flush()
            os.fsync(file.fileno())
        self._last = line["sum"]

    def _at(self, simulation: str) -> Path:
        return self._held / f"{simulation}.npz"

    def keep(self, future) -> int:
        """Put a sample's seasons by, and drop the oldest where there is no more room."""
        self._writes()
        path = self._at(future.id)
        if not path.exists():
            for left in self._held.glob("*.part"):
                left.unlink()  # By a program that was killed, or had no room. Only one writes here.
            held = {k: v for k, v in future._held.items() if isinstance(v, np.ndarray)}
            held["seen"] = np.array(sorted(future._held["seen"]), dtype=str)
            temporary = path.with_suffix(".part")
            with temporary.open("wb") as file:
                np.savez_compressed(file, **held)
            mark = hashlib.sha256(temporary.read_bytes()).hexdigest()
            _write(path.with_suffix(".sha256"), mark.encode())
            os.replace(temporary, path)
        os.utime(path)
        files = sorted(self._held.glob("*.npz"), key=lambda p: (p.stat().st_mtime_ns, p.name))
        size = sum(p.stat().st_size for p in files)
        for old in files:
            if size <= self.most or old == path:
                continue
            size -= old.stat().st_size
            old.unlink()
            old.with_suffix(".sha256").unlink(missing_ok=True)
        return size

    def load(self, simulation: str) -> dict | None:
        """The seasons of one simulation, or None where they are not kept or not whole."""
        path = self._at(simulation)
        try:
            raw, said = path.read_bytes(), path.with_suffix(".sha256").read_text()
        except FileNotFoundError:
            return None  # Dropped for room, perhaps just now.
        if hashlib.sha256(raw).hexdigest() != said:
            return None
        with np.load(path, allow_pickle=False) as file:
            held = {name: file[name] for name in file.files}
        return {**held, "seen": set(held["seen"].tolist()), "weight": None}


def _part(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".part")


def _write(path: Path, body: bytes) -> None:
    temporary = _part(path)
    temporary.write_bytes(body)
    os.replace(temporary, path)


# Making it.


class Answer(NamedTuple):
    """One chance as a projection recorded it, with how much of the simulation answered."""

    probability: float | None
    """Over the seasons that have an answer. None where none has."""
    standard_error: float | None
    draws: int
    """How many seasons had one."""
    unresolved: float
    """The share that had none, because a tie stands."""
    low: float
    """What the chance would be over all of them if none of those came out this way."""
    high: float
    """What it would be if all of them did."""


NOTHING = Answer(None, None, 0, 1.0, 0.0, 1.0)


@dataclass(frozen=True)
class Projection:
    """What was said of a season at one time, and what it rested on."""

    id: str
    record: Mapping
    """All of it as plain data. The ID is a digest of this."""
    future: object | None = None
    """The simulated seasons, or None where no projection could be made."""
    reuse: Reuse | None = None
    cost: Mapping[str, float] = field(default_factory=dict)
    """Seconds each step took here. Not part of the ID."""

    @property
    def at(self) -> datetime:
        return instant(datetime.fromisoformat(self.record["at"]))

    @property
    def flags(self) -> tuple[Flag, ...]:
        return tuple(Flag(*f) for f in self.record["flags"])

    @property
    def complete(self) -> bool:
        """Whether nothing is known to be missing or out of date in what it rests on."""
        return not self.record["flags"]

    @property
    def refused(self) -> str | None:
        """Why no projection could be made, where none was."""
        return self.record["refused"]

    def answer(self, team: str, what: str = "champion") -> Answer:
        """A chance with its error, the seasons behind it and the bounds ties leave it."""
        return NOTHING if self.refused else Answer(*self.record["chances"][team][what])

    def chance(self, team: str, what: str = "champion") -> float | None:
        return self.answer(team, what).probability

    def __str__(self):
        head = f"{self.record['at']} · {self.id[:12]}"
        lines = [head if not self.refused else f"{head} · none: {self.refused}"]
        for id, g in self.record["live"].items():
            lines.append(
                f"  {id}: {g['away']}-{g['home']} in period {g['period']}, home side wins "
                f"{g['chance']:.1%}, from {g['actions']} actions"
            )
        lines += [f"  news: {n['kind']} {n['fixture'] or ''}".rstrip() for n in self.record["news"]]
        lines += [f"  {f.kind}: {f.why}" for f in self.flags]
        return "\n".join(lines)


class Cause(NamedTuple):
    """One thing an earlier projection rested on that was told another way later."""

    fixture: str
    kind: str
    """``result`` or ``actions``."""
    matters: bool
    """Whether the game or the table stood another way because of it."""

    @property
    def why(self) -> str:
        if self.kind == "result":
            return f"the result of {self.fixture} was corrected"
        stood = "" if self.matters else ", and it stood as was said"
        return f"actions of {self.fixture} were corrected{stood}"


@dataclass(frozen=True, slots=True)
class Correction:
    """Everything a projection rested on that was told another way later."""

    causes: tuple[Cause, ...]
    """In the order they were found, those found together by fixture."""

    @property
    def matters(self) -> bool:
        """Whether any of them does."""
        return any(c.matters for c in self.causes)

    @property
    def why(self) -> str:
        """Every cause in words, those that matter first."""
        return "; ".join(c.why for c in sorted(self.causes, key=lambda c: not c.matters))

    def to_dict(self) -> dict:
        return {"matters": self.matters, "causes": [c._asdict() for c in self.causes]}


class Point(NamedTuple):
    """One team's chance at one time, in a timeline."""

    at: datetime
    chance: float | None
    """None where no projection could be made, or a tie left every season open."""
    standard_error: float | None
    complete: bool
    corrected: Correction | None
    """What it rested on that has since been corrected, or None."""
    projection: str
    unresolved: float
    """The share of its seasons with no answer, and the bounds that leaves."""
    low: float
    high: float


class Projector:
    """Makes a season's projections one after another, each from the one before.

    ``provider`` gives the chances, or is called with the season to make
    one that does. Its ``policy`` plays on the games under way. A game
    whose start has passed unheard is played as if still to come for a
    while, and said to be late. Only ``keep`` simulations are held in
    memory. With ``partial`` as None, a season that is short of games it
    owes is projected without them, and any other as it always is.
    """

    def __init__(
        self, records: Records, provider, *, draws: int = 10_000, seed: int = 0,
        store: Store | None = None, limits: Limits = Limits(), partial: bool | None = False,
        batch: int | None = None, keep: int = 2,
    ):  # fmt: skip
        if keep < 1:
            raise ValueError("keep at least the latest simulation")
        self.records, self.provider = records, provider
        self.draws, self.seed, self.partial = draws, seed, partial
        self.store, self.limits, self.batch, self.keep = store, limits, batch, keep
        self.projections: list[Projection] = []
        self.corrected: dict[str, Correction] = {}
        """Projections that rest on something corrected since, and what. ``marks`` has it
        as it was at an earlier time."""
        self._found: list[tuple[datetime, Cause, list[str]]] = []
        """Each cause when it was found, and the projections that rest on it."""
        self._futures: OrderedDict[str, object] = OrderedDict()
        self._laws: OrderedDict[tuple, object] = OrderedDict()
        if store is not None:
            store.about(
                {
                    "competition": records.competition.id,
                    "draws": draws,
                    "seed": seed,
                    "partial": partial,
                }
            )
            for line in store.lines():
                found = Projection(line["id"], line["record"], cost=line["cost"])
                if found.id != digest(canonical(found.record)):
                    raise ValueError(f"projection {found.id[:12]} is not what its ID says")
                self.projections.append(found)
                self._mark(found.at, {Cause(*told): ids for *told, ids in line["corrected"]})

    # One projection.

    def at(self, cutoff, *, watermarks=None) -> Projection:
        """The season projected from everything known by a time, later than the one before.

        With ``watermarks``, from what the ledgers held when they stood
        there.
        """
        cutoff = _time(cutoff)
        before = self.projections[-1] if self.projections else None
        if before is not None and cutoff <= before.at:
            raise ValueError(f"the projection at {stamp(before.at)} is as late. Start another")
        clock, cost = time.perf_counter(), {}
        marks = self.records.watermarks(watermarks)
        # Whatever goes wrong with the evidence from here on is recorded, not raised.
        reading = provider = future = reuse = None
        live, where, flags, play, chances, refused = {}, {}, [], (), {}, ""
        try:
            reading = self.records.read(cutoff, marks)
        except UNUSABLE as why:
            refused = f"the season cannot be read: {_said(why)}"
        cost["read"], clock = _since(clock)
        if reading is not None:
            try:
                provider = self._provided(reading.season)
            except UNUSABLE as why:
                refused = f"there are no chances for the season: {_said(why)}"
            else:
                live, where, flags = self._live(reading, provider)
                play, refused = self._doubts(reading.season, flags)
        cost["games"], clock = _since(clock)
        if not refused:
            try:
                future, reuse = self._simulate(reading.season, provider, live, play)
                chances = _chances(future)
            except UNUSABLE as why:
                future, reuse, refused = None, None, _said(why)
        if future is not None:
            refused = self._open(chances, flags)
            if refused:
                future, reuse, chances = None, None, {}
        if refused:
            flags.append(Flag("blocked", None, refused))
        cost["simulate"], clock = _since(clock)
        record = {
            "format": FORMAT,
            "simulated": True,
            "at": stamp(cutoff),
            "after": None if before is None else before.id,
            "watermarks": list(marks),
            "season": None if reading is None else reading.season.id,
            "provider": None if provider is None else provider.id,
            "play": list(play),
            "simulation": None if future is None else future.id,
            "refused": refused or None,
            "live": where,
            "flags": [list(f) for f in flags],
            "news": [] if reading is None else self._news(reading, where, provider),
            "chances": chances,
        }
        if future is not None and self.store is not None:
            clock = time.perf_counter()
            self.store.keep(future)
            cost["keep"], _ = _since(clock)
        found = Projection(digest(canonical(record)), record, future, reuse, cost)
        self._add(found, reading, provider)
        return found

    def _live(self, reading: Reading, provider):
        """Each game under way: where it stands by its actions, and how it may end from there."""
        season, laws, where, flags = reading.season, {}, {}, []
        for f in season.fixtures:
            if f.disputed:
                # Who won is not in doubt, and by how much is.
                flags.append(Flag("differs", f.id, f.disputed))
            if f.status == "settled" and f.starts is not None:
                since = (season.cutoff - f.starts).total_seconds()
                if 0 <= since <= self.limits.against and (told := _against(reading, f)):
                    flags.append(Flag("differs", f.id, told))
            if f.status != "in_progress":
                continue
            try:
                actions, heard, rules = reading.actions(f.id)
                if not actions:
                    raise ValueError("it is said to be under way, and no action of it is on record")
                seen = _prefixes(actions)[-1]
                state, law = self._law(_plays(provider, season, f), rules, actions, seen)
            except UNUSABLE as why:
                flags.append(Flag("unreadable", f.id, _said(why)))
                continue
            laws[f.id] = law
            where[f.id] = {
                "actions": len(actions),
                "seen": seen,
                "last": actions[-1].id,
                "heard": stamp(heard),
                "home": state.home,
                "away": state.away,
                "period": state.period,
                "clock": state.clock,
                "possession": state.possession,
                "chance": law.wins(),
                "law": digest(canonical(law.to_dict())),
            }
            silent = (season.cutoff - heard).total_seconds()
            if silent > self.limits.quiet:
                flags.append(Flag("quiet", f.id, f"nothing was heard for {silent:.0f} seconds"))
            board = reading.board(f.id) or {}
            shown = board.get("away"), board.get("home")
            if None not in shown and shown != (state.away, state.home):
                told = f"{state.away}-{state.home} by its actions, {shown[0]}-{shown[1]} on its own"
                flags.append(Flag("differs", f.id, f"{told} scoreboard"))
            if f.starts is not None:
                since = (season.cutoff - f.starts).total_seconds()
                if since > self.limits.long:
                    flags.append(Flag("overdue", f.id, f"it should have begun {_hours(since)} ago"))
        return laws, where, flags

    def _open(self, chances: dict, flags: list[Flag]) -> str:
        """Say how much ties leave without an answer, and why nothing is projected if all is."""
        held = [(a[3], team, what) for team, kept in chances.items() for what, a in kept.items()]
        if not held:
            return ""
        if min(held)[0] >= 1:
            return "a tie leaves every question open in every season"
        most, team, what = max(held, key=lambda h: h[0])
        if most > self.limits.open:
            name = self.records.competition.team(team).name
            flags.append(
                Flag("open", None, f"ties leave up to {most:.1%} of seasons without an answer, "
                                   f"as of whether {name} {_WORDS.get(what, what)}")
            )  # fmt: skip
        return ""

    def _law(self, policy, rules, actions, seen: str):
        key = policy.id, seen
        if key not in self._laws:
            state = policy.begin(rules, actions)
            self._laws[key] = state, policy.law(state, actions[-1])
            if len(self._laws) > 256:
                self._laws.popitem(last=False)
        self._laws.move_to_end(key)
        return self._laws[key]

    def _doubts(self, season: Season, flags: list[Flag]) -> tuple[tuple[str, ...], str]:
        """The fixtures to play although their start has passed, and why none can be projected."""
        play, why = [], [f"{f.fixture}: {f.why}" for f in flags if f.kind == "unreadable"]
        for f in season.fixtures:
            if f.status != "unresolved":
                continue
            since = 0.0 if f.starts is None else (season.cutoff - f.starts).total_seconds()
            silent = f.notes[:1] == ("its start has passed, with nothing heard since",)
            if silent and since <= self.limits.late:
                play.append(f.id)
                flags.append(
                    Flag("late", f.id, f"it should have begun {_hours(since)} ago, with no word")
                )
            else:
                why.append(f"{f.id}: {'; '.join(f.notes)}")
        return tuple(play), "; ".join(why)

    def _provided(self, season):
        made = self.provider
        return made if hasattr(made, "law") else made(season)

    def _partial(self, season) -> bool:
        return bool(season.audit().short) if self.partial is None else self.partial

    def _simulate(self, season, provider, live, play):
        last = next((p for p in reversed(self.projections) if not p.refused), None)
        how = dict(provider=provider, live=live, play=play, partial=self._partial(season))
        why = "it is the first"
        if last is not None:
            try:
                before = self.future(last)
            except UNUSABLE:
                # Starting from the last is only quicker. The answer is the same without it.
                why = "the one before cannot be made again"
            else:
                return refresh(before, season, **how)
        future = season.simulate(self.draws, seed=self.seed, batch=self.batch, **how)
        return future, Reuse(self.draws, self.draws, len(future.plan.games), why)

    def _add(self, found: Projection, reading: Reading | None, provider) -> None:
        bad = {} if reading is None else self._corrections(reading, provider)
        if found.future is not None:
            self._remember(found.future)
        self.projections.append(replace(found, future=None))
        self._mark(found.at, bad)
        if self.store is not None:
            # In one line with what found them, since no later projection would find them again.
            marks = [[*cause, ids] for cause, ids in bad.items()]
            self.store.add(
                {"id": found.id, "record": found.record, "cost": found.cost, "corrected": marks}
            )

    def _mark(self, at: datetime, bad: Mapping[Cause, list[str]]) -> None:
        self._found += [(at, cause, ids) for cause, ids in bad.items()]
        _gather(self.corrected, bad.items())

    def marks(self, until=None) -> dict[str, Correction]:
        """What was known to be wrong by a time: the marks of the projections made by then."""
        if until is None:
            return dict(self.corrected)
        until, held = _time(until), {}
        _gather(held, ((cause, ids) for at, cause, ids in self._found if at <= until))
        return held

    @property
    def found(self) -> tuple[tuple[datetime, Cause, tuple[str, ...]], ...]:
        """Each cause of a correction when it was found, and the projections that rest on it."""
        return tuple((at, cause, tuple(ids)) for at, cause, ids in self._found)

    def _remember(self, future) -> None:
        self._futures[future.id] = future
        self._futures.move_to_end(future.id)
        while len(self._futures) > self.keep:
            self._futures.popitem(last=False)

    # What changed, and what was wrong.

    def _results(self) -> dict[str, tuple[dict, int]]:
        """Each result counted so far, with the first projection that counted it as it is."""
        held: dict[str, tuple[dict, int]] = {}
        for n, p in enumerate(self.projections):
            for item in p.record["news"]:
                if "result" in item:
                    held[item["fixture"]] = item["result"], n
        return held

    def _news(self, reading: Reading, where: dict, provider) -> list[dict]:
        """What was on record now and not at the projection before."""
        read = (p.record for p in reversed(self.projections) if p.record["season"] is not None)
        before = next(read, None)
        news, held, now = [], self._results(), _settled(reading.season)
        for id, result in now.items():
            if id not in held or held[id][0] is None:
                news.append({"kind": "result", "fixture": id, "result": result})
            elif held[id][0] != result:
                news.append({"kind": "corrected result", "fixture": id, "result": result})
        for id in sorted(held.keys() - now.keys()):
            if held[id][0] is not None:
                news.append({"kind": "withdrawn result", "fixture": id, "result": None})
        was = {} if before is None else before["live"]
        for id, game in where.items():
            if id not in was:
                news.append({"kind": "begun", "fixture": id})
            elif game["seen"] != was[id]["seen"]:
                news.append({"kind": "actions", "fixture": id})
        since = None if before is None else instant(before["at"])
        news += [
            {"kind": "points", "fixture": None, "team": g.team, "points": g.points}
            for g in reading.season.given
            if g.known_at is not None and (since is None or g.known_at > since)
        ]
        now = None if provider is None else provider.id
        if before is not None and before["provider"] != now:
            news.append({"kind": "provider", "fixture": None})
        return news

    def _corrections(self, reading: Reading, provider) -> dict[Cause, list[str]]:
        """Earlier projections that rest on what is told another way now, by each cause."""
        found: dict[Cause, list[str]] = {}
        now = _settled(reading.season)
        for id, (result, n) in sorted(self._results().items()):
            if result is not None and now.get(id) != result:
                ids = [p.id for p in self.projections[n:]]
                if ids:
                    found[Cause(id, "result", True)] = ids
        if provider is None:
            # Where a game stood is not worked out without one. Another reading looks again.
            return found
        recent: dict[str, list[Projection]] = {}
        for p in self.projections:
            if (reading.season.cutoff - p.at).total_seconds() <= self.limits.recheck:
                known = self.corrected[p.id].causes if p.id in self.corrected else ()
                for id in p.record["live"]:
                    # Once it is known to have stood another way there is nothing worse to find.
                    if Cause(id, "actions", True) not in known:
                        recent.setdefault(id, []).append(p)
        for id, held in sorted(recent.items()):
            for p, matters in self._retold(reading, id, held, provider):
                cause = Cause(id, "actions", matters)
                if p.id not in self.corrected or cause not in self.corrected[p.id].causes:
                    found.setdefault(cause, []).append(p.id)
        return found

    def _retold(self, reading: Reading, id: str, projections, provider):
        """Those whose actions of a game are not what they were, and whether that matters."""
        try:
            actions, _, rules = reading.actions(id)
        except (KeyError, ValueError):
            actions, rules = (), None
        seen, at = set(_prefixes(actions)), {a.id: n for n, a in enumerate(actions)}
        for p in projections:
            game = p.record["live"][id]
            if game["seen"] in seen:
                continue
            # Where the game stood after the same last action, as it is told now.
            last, stood = at.get(game["last"]), None
            if last is not None:
                f = reading.season.fixture(id)
                try:
                    stood = _plays(provider, reading.season, f).begin(rules, actions[: last + 1])
                except UNUSABLE:
                    stood = None
            names = ("home", "away", "period", "clock", "possession")
            yield p, stood is None or any(getattr(stood, n) != game[n] for n in names)

    # Looking back.

    def future(self, projection: Projection):
        """The simulated seasons behind a projection, from memory, from disk or made again."""
        if projection.refused:
            raise Unsupported(f"no projection was made then: {projection.refused}")
        id = projection.record["simulation"]
        if id not in self._futures:
            reading = self.records.read(projection.at, projection.record["watermarks"])
            season, provider = reading.season, self._provided(reading.season)
            live, _, _ = self._live(reading, provider)
            play = tuple(projection.record["play"])
            held = None if self.store is None else self.store.load(id)
            if held is None:
                future = season.simulate(
                    self.draws, seed=self.seed, provider=provider, live=live, play=play,
                    partial=self._partial(season), batch=self.batch,
                )  # fmt: skip
            else:
                from .outlook import SeasonFuture
                from .simulate import BATCH

                plan = Plan(season, provider, self.seed, live, play, self._partial(season))
                future = SeasonFuture(
                    plan, held, draws=self.draws, batch=self.batch or BATCH, workers=1
                )
            if future.id != id:
                raise ValueError(
                    f"the projection of {projection.record['at']} cannot be made again: the "
                    "ledger, the rules or the chances are not what they were"
                )
            self._remember(future)
        return self._futures[id]

    def latest(self, now=None) -> tuple[Projection, float] | None:
        """The last projection there was by a time, and how many seconds old it was."""
        if not self.projections:
            return None
        now = self.projections[-1].at if now is None else _time(now)
        good = [p for p in _by(self.projections, now) if not p.refused]
        return (good[-1], (now - good[-1].at).total_seconds()) if good else None

    def history(self, team: str, what: str = "champion", *, until=None) -> tuple[Point, ...]:
        """One team's chance at every projection, with those to be wary of marked.

        With ``until``, the projections made by then and the marks they
        had then.
        """
        team, marks = self.records.competition.team(team).id, self.marks(until)
        found = []
        for p in self.projections if until is None else _by(self.projections, until):
            if not p.refused and what not in p.record["chances"][team]:
                raise Unsupported(f"no {what!r}. Kept: {sorted(p.record['chances'][team])}")
            told = p.answer(team, what)
            found.append(Point(p.at, *told[:2], p.complete, marks.get(p.id), p.id, *told[3:]))
        return tuple(found)

    def explain(
        self, team: str, what: str = "champion", *, since=None, until=None, corrected: bool = False
    ):
        """Why a chance moved between two projections: the two last, or those at two times.

        For a time the last projection made by then is taken. There are
        two ways to ask it of the past, and they answer differently.

        As it was known ``until`` then, which is the plain way. One whose
        season or game stood another way than it said is passed over if
        that was known by then. Nothing received or found out later has
        a part in it, so the answer is the same whenever it is asked.

        As ``corrected`` by all that the last projection of all knew. No
        projection is passed over. Each is made again with the results
        and the actions on record at its time as they are told now, and
        with nothing that happened after it.
        """
        team = self.records.competition.team(team).id
        how = dict(since=since, until=until, corrected=corrected)
        return self.explanations(what, teams=[team], **how)[team]

    def explanations(
        self, what: str = "champion", *, teams: Iterable[str] | None = None, since=None,
        until=None, corrected: bool = False, by: str = "kind",
    ) -> dict:  # fmt: skip
        """``explain`` for many teams at once, every one unless some are named.

        ``by="game"`` says what each game moved rather than each kind of news.
        """
        made = self.projections if until is None else _by(self.projections, until)
        good = [p for p in made if not p.refused]
        if not corrected and made:
            wrong = {id for id, told in self.marks(made[-1].at).items() if told.matters}
            good = [p for p in good if p.id not in wrong]
        last = good[-1:]
        first = good[:-1] if since is None else _by(good, since)
        if not first or first[-1] is last[0]:
            raise Unsupported("there are no two projections to compare")
        if corrected:
            one, two = (self.retold(p) for p in (first[-1], last[0]))
            note = f"as corrected by what was known at {stamp(self.projections[-1].at)}"
        else:
            one, two = self.future(first[-1]), self.future(last[0])
            note = f"as known at {stamp(made[-1].at)}"
        teams = self.records.competition.ids if teams is None else list(teams)
        asked = {team: _asked(two, team)[what] for team in teams}
        told = explain_changes(one, two, asked, by=by)
        return {team: replace(found, note=note) for team, found in told.items()}

    def retold(self, p: Projection):
        """What a projection would have been, had all it rested on been told as it is now."""
        then = self.records.read(p.at, p.record["watermarks"])
        last = next(x for x in reversed(self.projections) if x.record["season"] is not None)
        now = self.records.read(last.at, last.record["watermarks"])
        fixtures, live, provider = [], {}, None
        for f in then.season.fixtures:
            if f.status == "settled":
                told = now.season.fixture(f.id) if f.id in now.season._by_id else None
                if told is None or told.status != "settled":
                    raise Unsupported(f"the result of {f.id} was taken back, and none is given now")
                f = told
            fixtures.append(f)
        season = replace(
            then.season, fixtures=tuple(fixtures),
            origin={**then.season.origin, "corrected": list(now.watermarks)},
        )  # fmt: skip
        provider = self._provided(season)
        for f in fixtures:
            if f.status == "in_progress":
                # All that is told now up to the last action that had been heard of by then.
                heard = {a.id for a in then.actions(f.id)[0]}
                actions, _, rules = now.actions(f.id)
                known = [n for n, a in enumerate(actions) if a.id in heard]
                if not known:
                    raise Unsupported(f"nothing that was on record of {f.id} then is now")
                actions = actions[: known[-1] + 1]
                policy = _plays(provider, season, f)
                live[f.id] = self._law(policy, rules, actions, _prefixes(actions)[-1])[1]
        return season.simulate(
            self.draws, seed=self.seed, provider=provider, live=live,
            play=tuple(p.record["play"]), partial=self._partial(season), batch=self.batch,
        )  # fmt: skip


def _against(reading: Reading, f) -> str:
    """What a game's actions say against the result that was received for it, or nothing.

    The result stands. It is the source's last word, and a play list can
    be read wrong, but two accounts that disagree are not passed over.
    Scores its rules refused may each have counted or not, so what some
    count of them comes to is not another result.
    """
    if f.result.home is None:
        return ""
    try:
        actions, _, rules = reading.actions(f.id)
        state, skipped = refused(rules, actions) if actions else (None, ())
    except UNUSABLE:
        return ""
    if state is None or not rules.terminal(state):
        return ""
    told, own = (f.result.away, f.result.home), (state.away, state.home)
    lost = [a for a in skipped if a.points]
    if lost and not rules.sport.clock:
        return ""  # Where points do not add up to the score, one may have turned anything.
    if all(t - o in _sums(a.points for a in lost if a.side == side)
           for t, o, side in zip(told, own, ("away", "home"), strict=True)):  # fmt: skip
        return ""
    won = rules.winner(state)
    other = f.result.winner != (0 if won is None else 1 if won == "home" else -1)
    return (f"its result is {told[0]}-{told[1]} and its actions say {own[0]}-{own[1]}"
            + (f", with {len(lost)} of its scores refused" if lost else "")
            + (", so that another side won" if other else ""))  # fmt: skip


def _sums(points: Iterable[int]) -> set[int]:
    """All that some of these, none of them or all of them come to."""
    found = {0}
    for p in points:
        found |= {p + held for held in found}
    return found


def _plays(provider, season: Season, f):
    """How a provider plays on a game from where it stands."""
    plays = getattr(provider, "policy", None)
    if plays is None:
        raise Unsupported(f"{provider.name} does not say how it is played on from here")
    level = season.competition.draws and f.stage == REGULAR
    return plays(Matchup(*f.sides, f.stage, f.neutral, level, f.starts, f.id))


def _gather(held: dict[str, Correction], found) -> None:
    """Add causes to the marks of the projections they touch. Each is found once for each."""
    for cause, ids in found:
        for id in ids:
            held[id] = Correction((*(held[id].causes if id in held else ()), cause))


def _said(why: Exception) -> str:
    """What went wrong, with its kind where the words alone would not say."""
    return str(why) if isinstance(why, ValueError) else f"{type(why).__name__}: {why}"


def _settled(season: Season) -> dict[str, dict]:
    return {f.id: f.result.to_dict() for f in season.fixtures if f.status == "settled"}


def _time(value) -> datetime:
    return instant(
        value
        if isinstance(value, datetime)
        else datetime.fromisoformat(value.replace("Z", "+00:00"))
    )


def _by(projections, when) -> list[Projection]:
    when = _time(when)
    return [p for p in projections if p.at <= when]


def _since(clock: float) -> tuple[float, float]:
    now = time.perf_counter()
    return round(now - clock, 6), now


def _hours(seconds: float) -> str:
    return str(timedelta(seconds=round(seconds)))


def _prefixes(actions) -> list[str]:
    """A digest of the first action, of the first two, and so on.

    Two accounts of a game agree up to a moment when one's digest there
    is among the other's. Places in a source's numbering are left out,
    since a late insertion moves them and changes nothing that was said.
    """
    found, last = [], hashlib.sha256()
    for a in actions:
        last.update(canonical([a.key, a._content()]).encode())
        found.append(last.copy().hexdigest())
    return found


def _asked(future, team: str) -> dict:
    """The questions whose answers are kept for every team, by name."""
    look, competition = future.team(team), future.competition
    found = {}
    if future.plan.bracket is not None:
        found["champion"] = look.champion
        rounds = list(future.bracket.rounds)
        found.update({f"reaches {r}": look.reaches(r) for r in rounds})
    for name in competition.places:
        found.setdefault(name, look.finishes(name))
    return found


_WORDS = {"champion": "wins the title"}


def _chances(future) -> dict:
    """Every question kept for every team, also those a tie leaves without an answer."""
    found = {}
    for team in future.competition.ids:
        kept = {}
        for name, event in _asked(future, team).items():
            if future._unknown(event.needs).all():
                kept[name] = list(NOTHING)
                continue
            told = future.estimate(event)
            kept[name] = list(
                Answer(told.probability, told.standard_error, told.draws, told.unresolved,
                       told.low, told.high)
            )  # fmt: skip
        found[team] = kept
    return found


def replay(projector: Projector, times: Iterable) -> list[Projection]:
    """A projection at each of these times, in order, as each would have been made then."""
    return [projector.at(t) for t in times]


__all__ = [
    "Answer", "Cause", "Correction", "Flag", "Limits", "Point", "Projection", "Projector", "Reading", "Records",
    "Source", "Store", "Word", "replay",
]  # fmt: skip
