"""A whole night, or several, run through the service as a live source would fill it, with trouble.

    drill = Drill("/tmp/drill", stretch(Ledger(":memory:"), games=15), troubles=TROUBLES)
    drill.run()
    drill.checks()                      # what must hold of any run, and whether it did

The source is made up of what a recorded night holds. It shows each
game's whole play list as it stood, the way a live source does, and the
repository's own follower asks it, doubts it and takes what it shows
into a ledger of the drill's. The service projects from there. So what
runs is what would run with a live source, but for the connection: there
is none, and nothing here can open one.

Trouble comes by a plan: the source is down, slow, behind or cut short,
projections take long, the disk is full, the program is killed at its
busiest and finds its files damaged. Afterwards everything the source
ever told has to be there, every projection has to be one that can be
made again, and the last one the same as if nothing had happened.
"""

import copy
import errno
import json
import random
import time
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import zip_longest
from pathlib import Path
from typing import NamedTuple

from ...core import Fact, Scope, canonical, digest, instant, stamp
from ...ledger import Ledger
from .. import chain
from ..follow import Follower, Response, kept, polls
from ..future import EventKey, Unsupported
from ..grammar import FACT, Action, current, reduce
from ..intake import BOARD, CURSOR, Intake
from ..rules import BASKETBALL_RULES
from ..trajectory import play
from .night import Night, _apart, _result, _retold, _table, _written
from .service import Damaged, Pace, Service, Turned, _status, incidents, look, measures
from .story import Attacks
from .timeline import Projector, Records, Source, Store, _plays

KINDS = {
    "down": "the source gives no answer",
    "slow source": "each answer takes this many seconds",
    "behind": "this share of answers is minutes old, so that lists come out of order",
    "cut short": "this share of answers lacks the rest of its list",
    "garbled": "this share of answers cannot be read",
    "slow projection": "each projection takes this many seconds more",
    "no room": "nothing can be written to the disk",
    "killed": "the program is killed, at the busiest point it reaches, and stays down",
}


@dataclass(frozen=True, slots=True)
class Trouble:
    """One thing that goes wrong, some minutes after the first game was to begin."""

    kind: str
    at: float
    lasts: float = 0.0
    """Minutes."""
    much: float = 0.0
    """Seconds or a share, as its kind says."""
    damages: tuple[str, ...] = ()
    """For ``killed``: which files are damaged when it starts again. See ``damage``."""
    where: str = "asking"
    """For ``killed``: ``asking``, ``projecting`` or ``writing``."""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"trouble is one of {', '.join(KINDS)}")
        if self.where not in ("asking", "projecting", "writing") or min(self.lasts, self.much) < 0:
            raise ValueError("killed while asking, projecting or writing, and no time below zero")

    def __str__(self):
        told = f"minute {self.at:g}: {KINDS[self.kind]}".replace("this many", f"{self.much:g}")
        told = told.replace("this share", f"{self.much:.0%}")
        told += f", for {self.lasts:g} minutes" if self.lasts else ""
        told += f", while {self.where}" if self.kind == "killed" else ""
        return told + (f", and {', '.join(self.damages)} damaged" if self.damages else "")


TROUBLES = (
    Trouble("behind", 5, 150, 0.04),
    Trouble("cut short", 5, 150, 0.02),
    Trouble("garbled", 5, 150, 0.01),
    Trouble("down", 20, 5),
    Trouble("down", 40, 30),
    Trouble("killed", 78, 1, where="asking"),
    Trouble("killed", 82, 1, where="projecting"),
    Trouble("killed", 86, 1, where="writing"),
    Trouble("slow source", 92, 8, 1.5),
    Trouble("slow projection", 104, 8, 20.0),
    Trouble("no room", 116, 4),
    Trouble("killed", 126, 2, where="writing",
            damages=("status", "seasons", "log", "polls", "measures")),
)  # fmt: skip
"""Every kind, over one night."""


class Killed(BaseException):
    """What a program that is killed does not live to catch."""


# What is played.


def stretch(ledger, *, games: int = 15, days: int = 1, seed: int = 7, settled: int = 110,
            season=None, provider=None) -> Night:  # fmt: skip
    """Nights of an invented season on which that many games begin together, played once.

    The first game of each has one possession told four ways: a three,
    then a two, then by another player, then a two by him again. The
    second is first said to have been won by the other side.
    """
    from .synthetic import nba_format, strengths

    if ledger.watermark:
        raise ValueError("a night to replay goes into a new ledger of its own")
    if season is None:
        season = nba_format(settled)
        provider = provider or Attacks.rated(
            strengths().rating, home=2.5, note="invented, and the same that play the games"
        )
    if provider is None or games < 1 or days < 1:
        raise ValueError("give the season's provider, and one game and one day or more")
    rules = season.competition
    scope = Scope(rules.sport, rules.key, rules.season)
    left = sorted((f for f in season.remaining if f.starts), key=lambda f: (f.starts, f.id))
    first, chosen, met = left[0].starts, {}, set()
    for day in range(days):
        # No two sides meet twice in one stretch: nothing would tell those games apart.
        found = _apart([f for f in left if frozenset(f.sides) not in met], games, rules.ids)
        if not found:
            raise Unsupported(f"there are no {games} games for day {day + 1} with no team twice")
        chosen |= {f.id: first + timedelta(days=day) for f in found}
        met |= {frozenset(f.sides) for f in found}
    said = dict(scope=scope, source="invented", basis="recorded")
    known, facts, ends, planned = season.cutoff - timedelta(days=30), [], [], []
    for f in season.fixtures:
        starts = chosen.get(f.id, f.starts)
        if f.id not in chosen and f.result is None and starts is not None:
            starts += timedelta(days=days + 3)  # The rest of the season waits until after them.
        told = {"participants": list(f.sides), "starts_at": stamp(starts), "status": "scheduled"}
        facts.append(Fact(event_id=f.id, kind="schedule", revision=1, received_at=known,
                          value=told, **said))  # fmt: skip
        if f.result is not None:
            end = f.starts + timedelta(hours=3)
            facts.append(_result(f, f.result.home, f.result.away, end, said))
    for n, (id, starts) in enumerate(chosen.items()):
        f = season.fixture(id)
        key = EventKey(scope.sport, scope.competition, scope.season, id)
        told = play(BASKETBALL_RULES, _plays(provider, season, f), key, seed=seed,
                    slot=f"{id} as it was played")  # fmt: skip
        rows, ended = _written(told.actions, starts), told.state
        if n % games == 0:
            rows, ended = _retold(rows)
            two = max((a for a in rows if a.points == 2 and a.revision == 2), key=lambda a: a.key)
            other = replace(two, revision=3, actors=("another",),
                            available_at=two.available_at + timedelta(minutes=2))  # fmt: skip
            back = replace(two, revision=4, available_at=two.available_at + timedelta(minutes=5))
            rows += [other, back]
            planned.append(f"{id}: one possession is told four ways")
        over, home, away = max(a.available_at for a in rows), ended.home, ended.away
        facts += [a.fact("invented") for a in rows]
        board = {"home": home, "away": away, "state": "post"}
        if n % games == 1 % games and games > 1:
            facts.append(_result(f, away, home, over + timedelta(minutes=4), said))
            planned.append(f"{id}: the other side is said to have won, for half an hour")
            ends.append(over + timedelta(minutes=34))
            facts.append(_with(_result(f, home, away, ends[-1], said), revision=2))
        else:
            ends.append(over + timedelta(minutes=9))
            facts.append(_result(f, home, away, ends[-1], said))
        facts.append(Fact(event_id=id, kind=BOARD, revision=1, received_at=over, value=board,
                          **said))  # fmt: skip
    ledger.append(facts, provenance={"writer": "statseye drill", "simulated": True})
    source = Source(ledger, scope, "invented", rules=BASKETBALL_RULES)
    return Night(
        Records(rules, [source]), provider, tuple(chosen), first, max(ends),
        title=f"{games} invented games at once" + (f", {days} days running" if days > 1 else ""),
        note="Every team, player and result here is made up, and so is every chance.",
        invented=True, teams=_table(season, "invented", "synthetic"), planned=tuple(planned),
    )  # fmt: skip


def small(ledger, *, games: int = 2, **how) -> Night:
    """A ``stretch`` of a season of four teams, for a drill that takes a minute."""
    from .night import invented
    from .synthetic import four

    season = four()
    provider = invented(Ledger(":memory:"), season, games=games).provider
    return stretch(ledger, games=games, season=season, provider=provider, **how)


def _with(fact: Fact, **other) -> Fact:
    """The same fact with something else said of when it came."""
    return Fact.from_dict({k: v for k, v in {**fact.to_dict(), **other}.items() if v is not None})


# The source.


class Site:
    """What a source showed at each time, put together from a recorded night. It is the supply.

    Each turn it asks itself for the list of every game that is on,
    through a ``Follower``, and brings in the schedule and the results
    that are out. Everything is received when it is received here, not
    when the recording had it.
    """

    name, asks = "a recorded night shown again", False
    settled = timedelta(minutes=20)
    """How long a game's list is asked for after nothing more will come of it."""

    def __init__(self, night: Night, main: Ledger, plays: Ledger, keep: Path, *, clock, sleep,
                 troubles: Iterable[Trouble] = (), takes: float = 0.1, seed: int = 0):  # fmt: skip
        (source,) = night.records.sources
        self.night, self.source, self.main = night, source, main
        self.clock, self.sleep, self.takes, self.seed = clock, sleep, takes, seed
        self.troubles = tuple(troubles)
        self.strike = lambda where: None
        view = source.ledger.view(source.scope, mode=source.mode)
        self._facts, shown = [], {id: [] for id in night.games}
        self._boards: dict[str, list] = {id: [] for id in night.games}
        for fact in view.changes(datetime.max.replace(tzinfo=night.start.tzinfo)):
            if fact.kind in ("schedule", "result"):
                self._facts.append(fact)
            elif fact.kind == FACT and fact.event_id in shown:
                shown[fact.event_id].append(Action.of(fact))
            elif fact.kind == BOARD and fact.event_id in shown:
                self._boards[fact.event_id].append(fact)
        self.shown = {id: sorted(rows, key=lambda a: a.available_at) for id, rows in shown.items()}
        self.ends = {id: rows[-1].available_at for id, rows in self.shown.items() if rows}
        self._body: dict[tuple, bytes] = {}
        self._asked = dict.fromkeys(night.games, 0)
        self.follower = Follower(Intake(plays, source.scope, source.source), _read, fetch=self._answer,
                                 keep=keep, clock=clock, board=lambda a: a["board"])  # fmt: skip
        held = main.view(source.scope).changes(datetime.max.replace(tzinfo=night.start.tzinfo))
        done = {(f.event_id, f.kind, f.revision) for f in held}
        self._left = [f for f in self._facts if (f.event_id, f.kind, f.revision) not in done]

    def now(self, kind: str) -> Trouble | None:
        """The trouble of a kind there is at this minute."""
        minute = (self.clock() - self.night.start).total_seconds() / 60
        for t in self.troubles:
            if t.kind == kind and t.at <= minute < t.at + t.lasts:
                return t
        return None

    def on(self, now: datetime) -> list[str]:
        """The games to ask for."""
        return [id for id, rows in self.shown.items()
                if rows and rows[0].available_at <= now < self.ends[id] + self.settled]  # fmt: skip

    def poll(self, now: datetime) -> int:
        if self.now("down"):
            self.sleep(self.takes)
            raise OSError(errno.ECONNREFUSED, "the source does not answer")
        new = [f for f in self._left if f.available_at <= now]
        if new:
            at = self.clock()
            self.main.append(
                [_with(f, received_at=stamp(at), ready_at=None, basis="recorded") for f in new],
                provenance={"writer": "statseye drill", "simulated": True},
            )
            self._left = self._left[len(new) :]
        found, games = len(new), self.on(now)
        for id in games:
            self.strike("asking")
            key = EventKey.of(self.source.scope, id)
            found += self.follower.poll(key, f"drill:{id}").changed
        return found

    def _answer(self, url: str) -> Response:
        id = url.partition(":")[2]
        slow = self.now("slow source")
        self.sleep(slow.much if slow else self.takes)
        at = self.clock()
        self._asked[id] += 1
        # By the minute and not by the count, so that a program started again meets the same.
        luck = random.Random(f"{self.seed} {id} {stamp(at)}")
        body = self.body(id, at)
        if (t := self.now("behind")) and luck.random() < t.much:
            body = self.body(id, at - timedelta(seconds=luck.uniform(20, 240)))
        elif (t := self.now("cut short")) and luck.random() < t.much:
            told = json.loads(body)
            told["plays"] = told["plays"][: int(len(told["plays"]) * luck.random())]
            body = canonical(told).encode()
        elif (t := self.now("garbled")) and luck.random() < t.much:
            body = body[: len(body) // 2]
        return Response(body, at, url)

    def body(self, id: str, at: datetime) -> bytes:
        """One game's list as it stood at a time."""
        rows = self.shown[id]
        n = sum(a.available_at <= at for a in rows)
        board = [f.data for f in self._boards[id] if f.available_at <= at]
        key = id, n, len(board)
        if key not in self._body:
            plays = [
                {"key": a.key or a.id, "kind": a.kind, "period": a.period, "clock": a.clock,
                 "side": a.side, "points": a.points, "actors": list(a.actors),
                 "detail": dict(a.detail), "when": a.effective_at and stamp(a.effective_at)}
                for a in current(rows[:n])
            ]  # fmt: skip
            told = {"plays": plays, "board": dict(board[-1]) if board else None}
            for old in [k for k in self._body if k[0] == id]:
                del self._body[old]
            self._body[key] = canonical(told).encode()
        return self._body[key]


def _read(answer, event: EventKey) -> list[Action]:
    """The actions of one answer of a ``Site``."""
    return [
        Action(event, n + 1, p["kind"], period=p["period"], clock=p["clock"], side=p["side"],
               points=p["points"], actors=tuple(p["actors"]), detail=p["detail"], key=p["key"],
               effective_at=p["when"] and _time(p["when"]))
        for n, p in enumerate(answer["plays"])
    ]  # fmt: skip


def _time(text: str) -> datetime:
    return instant(datetime.fromisoformat(text.replace("Z", "+00:00")))


# Time, room and harm.


class Working(Turned):
    """Recorded time in which waiting takes no time and work takes as long as it does."""

    def __init__(self, at: datetime):
        super().__init__(at)
        self._since = time.perf_counter()

    def __call__(self) -> datetime:
        return self.at + timedelta(seconds=time.perf_counter() - self._since)


@contextmanager
def no_room():
    """Every write of this program to a file fails, by the system's own hand."""
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def damage(folder: str | Path, what: str) -> bool:
    """Harm one of a stopped service's files, as a machine that loses its power can.

    ``status`` leaves the sign of life empty. ``log``, ``polls`` and
    ``measures`` leave half a line at the end. ``seasons`` changes a byte
    in the latest simulation that is kept.
    """
    folder = Path(folder)
    if what == "seasons":
        found = (folder / "projections" / "seasons").glob("*.npz")
        path = max(found, key=lambda p: (p.stat().st_mtime_ns, p.name), default=None)
        if path is None:
            return False
        raw = bytearray(path.read_bytes())
        raw[len(raw) // 2] ^= 0xFF
        path.write_bytes(raw)
        return True
    path = {
        "status": folder / "status.json",
        "log": folder / "projections" / "timeline.jsonl",
        "polls": folder / "kept" / "polls.jsonl",
        "measures": folder / "measures.jsonl",
    }[what]
    if not path.exists():
        return False
    if what == "status":
        path.write_bytes(b"")
    else:
        with path.open("ab") as file:
            file.write(b'{"cut sho')
    return True


# All of it.


class _Struck(Projector):
    """A projector that trouble can come to."""

    drill = None

    def at(self, cutoff, **how):
        if slow := self.drill.site.now("slow projection"):
            self.drill.clock.sleep(slow.much)
        self.drill._strike("projecting")
        return super().at(cutoff, **how)

    def _add(self, *told) -> None:
        self.drill._strike("writing")
        super()._add(*told)


def _anew(provider):
    """The same provider with nothing worked out yet, as a program that starts again has it."""
    made = copy.copy(provider)
    for name, held in vars(made).items():
        if name.startswith("_") and isinstance(held, dict):
            setattr(made, name, {})
    return made


_EVER = datetime.max.replace(tzinfo=UTC)
_LOOK = timedelta(minutes=2)
"""How far around a window a poll or a projection can be that it had to wait for."""


class Window(NamedTuple):
    """A time in which something had to be done: a projection, or the source asked."""

    kind: str
    """``start``, the first projection. ``news``, one with what came in. ``quiet``, one with nothing
    new. ``asking``, a game asked for again, or a result fetched that was out."""
    since: datetime
    by: datetime
    at: datetime | None
    """When there was one, or None."""
    excused: str
    """What the plan had go wrong, where that is why it was longer."""

    @property
    def met(self) -> bool:
        return self.at is not None and self.at <= self.by

    def __str__(self):
        why = {"start": "the service began", "news": "something came in", "quiet": "the last one",
               "asking": "the source had more or was last asked"}  # fmt: skip
        when = "there was none" if self.at is None else f"it was made at {stamp(self.at)}"
        return (f"{why[self.kind]} at {stamp(self.since)}, the next was due by {stamp(self.by)} "
                f"and {when}")  # fmt: skip


class Coverage(NamedTuple):
    """All that was due in a run, and the projections that could not be made."""

    windows: tuple[Window, ...]
    refused: tuple[datetime, ...]

    @property
    def missed(self) -> tuple[Window, ...]:
        return tuple(w for w in self.windows if not w.met)

    def __str__(self):
        rows = ["  what was due         expected  in time  excused  missed"]
        for kind in ("start", "news", "quiet", "asking"):
            held = [w for w in self.windows if w.kind == kind]
            late = sum(w.met and bool(w.excused) for w in held)
            met = sum(w.met for w in held) - late
            rows.append(f"    {kind:<18}{len(held):>9}{met:>9}{late:>9}{len(held) - met - late:>8}")
        return "\n".join(rows)


class Drill:
    """A night in a folder of its own, with its troubles. Run again it goes on from where it was.

    ``clock`` is ``Working`` for times as they are on this machine, or
    ``Turned`` for one that is the same every time, where an answer
    takes ``takes`` seconds and a projection none.
    """

    def __init__(self, folder: str | Path, night: Night, *, troubles: Iterable[Trouble] = (),
                 pace: Pace | None = None, draws: int = 2_000, seed: int = 42, takes: float = 0.1,
                 clock=Working):  # fmt: skip
        self.folder, self.night, self.draws, self.seed = Path(folder), night, draws, seed
        self.troubles = tuple(sorted(troubles, key=lambda t: (t.at, t.kind)))
        self.pace = pace or Pace(turn=5, gap=20, every=300, wait=5, most=60, silent=60)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._files = self.folder / "ledger.sqlite", self.folder / "plays.sqlite"
        at, self._met = night.start - timedelta(minutes=5), set()
        try:
            before = _status(self.folder)
        except Damaged:
            before = None
        made, told = measures(self.folder), incidents(self.folder)
        times = [at, *([] if before is None else [instant(before["beat"])])]
        times += [instant(m["done"]) for m in made[-1:]] + [instant(i["at"]) for i in told[-1:]]
        # A kill can come after any of what a turn writes, and before the rest of it.
        try:
            saved, _ = chain.read(self.folder / "projections" / "timeline.jsonl")
        except ValueError:
            saved = []  # The service says so itself, and writes nothing to it.
        times += [instant(line["record"]["at"]) for line in saved[-1:]]
        for path in self._files:
            with Ledger(path) as ledger:
                (last,) = ledger._db.execute("SELECT max(available) FROM facts").fetchone()
            times += [] if last is None else [instant(last)]
        self.clock, self.takes = clock(max(times)), takes
        self.lives = 0
        self.site = self.service = None
        self._ledgers: list[Ledger] = []

    @property
    def minute(self) -> float:
        return (self.clock() - self.night.start).total_seconds() / 60

    def _open(self) -> Service:
        """The program as it starts: everything it knows is read from the folder."""
        self.close()
        main, plays = self._ledgers = [Ledger(path) for path in self._files]
        self.site = self._source(main, plays)
        self.site.strike = self._strike
        self.lives += 1
        self._provider = _anew(self.night.provider)
        self.service = Service(self.folder, self._projector, supply=self.site, pace=self.pace,
                               clock=self.clock, sleep=self.clock.sleep)  # fmt: skip
        return self.service

    def _source(self, main: Ledger, plays: Ledger) -> Site:
        return Site(self.night, main, plays, self.folder / "kept", clock=self.clock,
                    sleep=self.clock.sleep, troubles=self.troubles, takes=self.takes,
                    seed=self.seed)  # fmt: skip

    def records(self, main: Ledger, plays: Ledger) -> Records:
        """The night's records, as the drill's own ledgers have them."""
        (source,) = self.night.records.sources
        own = replace(source, ledger=main, plays=plays, mode="recorded")
        return Records(self.night.records.competition, [own])

    def _projector(self, store: Store) -> Projector:
        made = _Struck(self.records(*self._ledgers), self._provider, draws=self.draws,
                       seed=self.seed, store=store)  # fmt: skip
        made.drill = self
        return made

    def _strike(self, where: str) -> None:
        """Kill the program if it is time to, and this is where."""
        for t in self.troubles:
            if t.kind == "killed" and t.where == where and t not in self._met:
                # A night run again meets only what is still to come.
                if t.at <= self.minute < t.at + 10:
                    self._met.add(t)
                    self._last = t
                    raise Killed(str(t))

    def run(self, minutes: float | None = None) -> "Drill":
        """Run to some minutes after the first start, or until all is over and settled."""
        end = self.night.end + timedelta(minutes=30)
        if minutes is not None:
            end = min(end, self.night.start + timedelta(minutes=minutes))
        while self.clock() < end:
            try:
                with self._open() as service:
                    while self.clock() < end:
                        if self.site.now("no room"):
                            with no_room():
                                service.turn()
                        else:
                            service.turn()
                        self.clock.sleep(self.pace.turn)
            except Killed:
                self.clock.sleep(60 * self._last.lasts)
                for what in self._last.damages:
                    damage(self.folder, what)
        return self

    def close(self) -> None:
        for ledger in self._ledgers:
            ledger.close()
        self._ledgers = []

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        self.close()

    # Afterwards.

    def checks(self, *, again: int = 25) -> dict[str, str | None]:
        """What must hold of any run, each with what is wrong with it, or None.

        ``again`` projections, spread over the whole run, are made again
        from the ledgers. Run to the end first.
        """
        if self.clock() < self.night.end:
            raise ValueError(f"the night is not over: run it on from minute {self.minute:.0f}")
        self._ready()
        records = self.records(*self._ledgers)
        projector = Projector(records, self.night.provider, draws=self.draws, seed=self.seed,
                              store=Store(self.folder / "projections", reads=True))  # fmt: skip
        return {
            "it asked and projected whenever it was time": self._made(),
            "nothing the source told is missing": self._missing(records),
            "each projection can be made again": self._again(projector, again),
            "each projection stands where the source did": self._stood(projector, again),
            "the last is as if nothing had happened": self._ended(projector),
            "no news waited longer than was promised": self._waited(),
            "what was asked meanwhile has the same answer now": self._asked(projector),
            "nothing failed but in trouble": self._failed(),
            "everything that went wrong was put on record, once, and is over": self._told(),
            "nothing is wrong now": self._now(),
        }

    def _ready(self) -> None:
        """Opened again after the end, there is still what the source had to be held against."""
        if not self._ledgers:
            self._ledgers = [Ledger(path) for path in self._files]
        if self.site is None:
            self.site = self._source(*self._ledgers)

    def coverage(self) -> "Coverage":
        """When the source had to be asked and a projection made, and whether it was done.

        Nothing the service says of its own timing is asked: not why it
        projected, not what it thinks it missed. What was due follows
        from the pace, from when the source had something, from when each
        record came into the ledgers, from the start and the end, and
        from when the plan had the program down. What was done is what
        the logs of polls and of projections hold. Only
        how long a projection took is taken from the measurements, or
        from the log where a crash lost one.
        """
        self._ready()
        told = [(i["kind"], _time(i["at"])) for i in incidents(self.folder)
                if i["about"] == "service"]  # fmt: skip
        begun = [at for kind, at in told if kind == "started"]
        if not begun:
            return Coverage((), ())
        stopped = [at for kind, at in told if kind == "stopped"]
        end = stopped[-1] if stopped else self.clock()
        lines, _ = chain.read(self.folder / "projections" / "timeline.jsonl")
        made = [(_time(x["record"]["at"]), x["record"]) for x in lines]
        good = [(at, r) for at, r in made if not r["refused"]]
        took = {_time(x["record"]["at"]): sum(x["cost"].values()) for x in lines}
        took |= {_time(m["at"]): m["took"] for m in measures(self.folder)}
        asked = self._polls()
        rounds, works, pace = self._rounds(asked), sorted(took.items()), self.pace
        away = self._away([at for kind, at in told if kind == "recovered"])

        def slack(since: datetime, until: datetime) -> float:
            """What a turn, the asking in it and the projections around it take."""
            most = []
            for held in (rounds, works):
                first = bisect_left(held, since - _LOOK, key=lambda x: x[0])
                last = bisect_right(held, until + _LOOK, key=lambda x: x[0])
                most.append(max((s for _, s in held[first:last]), default=0.0))
            return pace.bound(poll=most[0], projection=most[1]) + 1

        def window(kind: str, since: datetime, due: float, at: datetime | None) -> Window:
            by, why = since + timedelta(seconds=due), ""
            by += timedelta(seconds=slack(since, by))
            if at is None or at > by:
                # Time in which the program could do nothing is added, and said.
                for first, last, what, about in away:
                    if first <= by and since <= last and (about is None or about == kind):
                        by = max(by, last + timedelta(seconds=slack(last, last)))
                        why = what
            return Window(kind, since, by, at, why)

        found = [window("start", begun[0], 0.0, good[0][0] if good else None)]
        times = [at for at, _ in good]
        for one, two in zip_longest(times, times[1:]):
            found.append(window("quiet", one, pace.every, two))
        for came, at in self._counted(good):
            if came >= begun[0]:
                found.append(window("news", came, 0.0, at))
        found = [(w, end) for w in found]
        for since, at, over in self._owed(asked, begun[0]):
            found.append((window("asking", since, 0.0, at), min(end, over)))
        # What was not due before the run, or the game, was over was never owed.
        owed = [w for w, over in found if w.at is not None or w.by < over]
        refused = tuple(at for at, r in made if r["refused"])
        return Coverage(tuple(sorted(owed, key=lambda w: (w.since, w.kind))), refused)

    def _polls(self) -> list[tuple[str, datetime, float]]:
        """Each time a game was asked for, and how long the answer took."""
        found = []
        if (self.folder / "kept" / "polls.jsonl").exists():
            for line in polls(self.folder / "kept"):
                at = _time(line["asked"])
                done = line.get("received") or line.get("completed") or line["asked"]
                found.append((line["event"], at, (_time(done) - at).total_seconds()))
        return sorted(found, key=lambda x: x[1])

    @staticmethod
    def _rounds(asked: list) -> list[tuple[datetime, float]]:
        """Each time every game that was on was asked for, one after another, and how long."""
        found, had = [], set()
        for event, at, took in asked:
            if not found or event in had:
                found.append((at, 0.0))
                had = set()
            had.add(event)
            found[-1] = found[-1][0], found[-1][1] + took
        return found

    def _owed(self, asked: list, begun: datetime):
        """When a game was to be asked for or a result to be fetched, when that was done, and until
        when there was any need to."""
        for id, rows in self.site.shown.items():
            if rows:
                first, over = rows[0].available_at, self.site.ends[id] + self.site.settled
                times = [at for event, at, _ in asked if event == id and at < over]
                for since, at in zip([max(first, begun), *times], [*times, None], strict=True):
                    yield since, at, over
        came = {
            (f.event_id, f.kind, f.revision): f.available_at
            for f in self._ledgers[0].view(self.site.source.scope).changes(self.clock())
        }
        for f in self.site._facts:
            at = came.get((f.event_id, f.kind, f.revision))
            yield max(f.available_at, begun), at, _EVER

    def _away(self, recovered: list[datetime]) -> list[tuple[datetime, datetime, str, str | None]]:
        """When the program was not there or could not work, by the plan and not by its word.

        The last says what it could not do, or None for anything at all.
        """
        found = []
        at = lambda minute: self.night.start + timedelta(minutes=minute)  # noqa: E731
        for t in self.troubles:
            if t.kind == "no room":
                # It tries again after a wait, which grows to the longest.
                last = at(t.at + t.lasts) + timedelta(seconds=self.pace.most)
                found.append((at(t.at), last, str(t), None))
            elif t.kind == "down":
                last = at(t.at + t.lasts) + timedelta(seconds=self.pace.most)
                found.append((at(t.at), last, str(t), "asking"))
            elif t.kind == "killed":
                back = [r for r in recovered if at(t.at + t.lasts) <= r <= at(t.at + t.lasts + 11)]
                if back:
                    found.append((back[0] - timedelta(minutes=t.lasts), back[0], str(t), None))
        known = {last for _, last, *_ in found}
        # Killed by somebody else. No time passes here while nothing runs, so none is excused
        # but what the program had begun.
        found += [(r, r, "the program was killed", None) for r in recovered if r not in known]
        return sorted(found, key=lambda x: x[:2])

    def _counted(self, good: list) -> Iterable[tuple[datetime, datetime | None]]:
        """When each record came in, and the first projection that had it."""
        for n, path in enumerate(self._files):
            with Ledger(path) as ledger:
                rows = ledger._db.execute(
                    "SELECT available, batch FROM facts WHERE kind != ? GROUP BY available, batch "
                    "ORDER BY batch, available", (CURSOR,)
                ).fetchall()  # fmt: skip
            # A projection has the records that were in by its time, of the batches it had read.
            # Both only grow, so what one has every later one has.
            for available, batch in rows:
                came, k = instant(available), None
                low, high = 0, len(good)
                while low < high:
                    k = (low + high) // 2
                    at, record = good[k]
                    if came <= at and batch <= record["watermarks"][0][n]:
                        high = k
                    else:
                        low = k + 1
                yield came, good[low][0] if low < len(good) else None

    def _made(self) -> str | None:
        told = self.coverage()
        if not told.windows:
            return "the service never began"
        if told.refused:
            return (f"{len(told.refused)} projections could not be made, the first at "
                    f"{stamp(told.refused[0])}")  # fmt: skip
        if missed := told.missed:
            return f"{len(missed)} of {len(told.windows)} times it was not: {missed[0]}"
        return None

    def _missing(self, records: Records) -> str | None:
        reading, wrong = records.read(self.clock()), []
        for id, rows in self.site.shown.items():
            held, _, _ = reading.actions(id)
            if [_core(a) for a in held] != [_core(a) for a in current(rows)]:
                wrong.append(id)
        if self.site._left:
            wrong.append(f"{len(self.site._left)} results or fixtures")
        return f"not as the source has it: {', '.join(wrong)}" if wrong else None

    def _sample(self, projector: Projector, count: int) -> list:
        good = [p for p in projector.projections if not p.refused]
        step = max(1, len(good) // count) if count else len(good) + 1
        return good[::step]

    def _again(self, projector: Projector, count: int) -> str | None:
        fresh = Projector(projector.records, self.night.provider, draws=self.draws, seed=self.seed)
        for p in self._sample(projector, count):
            try:
                made = fresh.future(p)  # With no store it can only be simulated.
            except ValueError as why:
                return f"{p.record['at']}: {why}"
            from .timeline import _chances

            if canonical(_chances(made)) != canonical(p.record["chances"]):
                return f"{p.record['at']}: made again, it says something else"
        return None

    def _stood(self, projector: Projector, count: int) -> str | None:
        """Each game where the last list that was taken by then had it."""
        taken: dict[str, list] = {}
        for line in polls(self.folder / "kept"):
            if line["status"] in ("taken", "repeat"):
                taken.setdefault(line["event"], []).append(
                    (_time(line["received"]), line["sha256"])
                )
        for p in self._sample(projector, count):
            for id, game in p.record["live"].items():
                sums = [sha for at, sha in taken[id] if at <= p.at]
                told = json.loads(kept(self.folder / "kept", sums[-1]))
                rows = _read(told, EventKey.of(self.night.records.sources[0].scope, id))
                state = reduce(self.night.records.sources[0].rules, rows)
                if any(getattr(state, n) != game[n] for n in ("home", "away", "period", "clock")):
                    return f"{p.record['at']}: {id} stood otherwise"
        return None

    def _ended(self, projector: Projector) -> str | None:
        if not projector.projections:
            return "there is none"
        made = projector.projections[-1]
        calm = Projector(self.night.records, self.night.provider, draws=self.draws, seed=self.seed)
        right = calm.at(made.at)
        if made.refused or right.refused:
            return f"it is refused: {made.refused or right.refused}"
        if canonical(made.record["chances"]) != canonical(right.record["chances"]):
            return "its chances are others"
        return None

    def _waited(self) -> str | None:
        late = [(m["at"], s - m["bound"]) for m in measures(self.folder) if not m["hindered"]
                for s, _ in m["waits"] if s > m["bound"] + 0.1]  # fmt: skip
        if late:
            at, by = max(late, key=lambda x: x[1])
            return f"{len(late)} times, at the worst by {by:.1f} seconds at {at}"
        return None

    def _asked(self, projector: Projector) -> str | None:
        held: dict[str, str] = {}
        for asked, said, *_ in answers(self.folder):
            key = canonical(asked)
            if key not in held:
                held[key] = answer(projector, asked)
            if held[key] != said:
                return f"{asked} was answered otherwise while the service ran"
        return None

    def _failed(self) -> str | None:
        """Asking fails when the source is down, and anything does when nothing can be written."""
        may = {"supply": ("down", "no room"), "projection": ("no room",), "disk": ("no room",)}
        for i in incidents(self.folder):
            minute = (_time(i["at"]) - self.night.start).total_seconds() / 60
            if i["kind"] == "wrong" and i["about"] in may and not any(
                t.kind in may[i["about"]] and t.at <= minute <= t.at + t.lasts + 1
                for t in self.troubles
            ):  # fmt: skip
                return f"{i['about']} failed at {i['at']}: {i['why']}"
        return None

    def _told(self) -> str | None:
        wrong, open_ = [], set()
        for i in incidents(self.folder):
            if i["kind"] == "wrong":
                if i["about"] in open_:
                    wrong.append(f"{i['about']} was said twice, at {i['at']}")
                open_.add(i["about"])
            elif i["kind"] == "over":
                if i["about"] not in open_:
                    wrong.append(f"{i['about']} was over before it began, at {i['at']}")
                open_.discard(i["about"])
        return "; ".join(wrong + [f"{about} is not over" for about in sorted(open_)]) or None

    def _now(self) -> str | None:
        found = look(self.folder, self.clock())
        return None if found.state == "stopped" and not found.why else f"{found.state}: {found.why}"


# Questions from another program.


def question(rng: random.Random, projector: Projector) -> list:
    """One about the past: what was said of a team by then, and what it rested on."""
    good = [p for p in projector.projections if not p.refused]
    p = rng.choice(good)
    team = rng.choice(projector.records.competition.ids)
    kind = rng.choices(("said", "marks", "moved", "typed"), (70, 15, 14, 1))[0]
    return [kind, team, stamp(p.at)]


def answer(projector: Projector, asked: list) -> str:
    """The answer to a ``question``, as a digest. It may not change with anything that came later."""
    from .ask import World, ask

    kind, team, at = asked
    until = _time(at)
    if kind == "said":
        told = [[stamp(p.at), p.chance, p.standard_error, p.projection, p.unresolved]
                for p in projector.history(team, until=until)[-20:]]  # fmt: skip
    elif kind == "marks":
        told = {id: c.to_dict() for id, c in projector.marks(until).items()}
    elif kind == "moved":
        try:
            told = projector.explain(team, until=until).to_dict()
        except Unsupported as why:
            told = str(why)
    else:
        made = next(p for p in projector.projections if p.at == until)
        world = World(future=projector.future(made))
        told = ask(world, f"chance of champion({team})").to_dict()
    return digest(canonical(told))


def _asks(folder: str, making: tuple, draws: int, seed: int, every: int) -> None:
    """Ask, for as long as the drill runs, and write down each answer and how long it took."""
    folder, rng = Path(folder), random.Random(f"questions {seed}")
    make, how = making
    drill = Drill.__new__(Drill)
    drill.night = make(Ledger(":memory:"), **how)
    stop, out = folder / "asking", (folder / "answers.jsonl").open("a")
    while stop.exists():
        if not (folder / "projections" / "timeline.jsonl").exists():
            time.sleep(0.05)
            continue
        with Ledger(folder / "ledger.sqlite") as main, Ledger(folder / "plays.sqlite") as plays:
            projector = Projector(drill.records(main, plays), drill.night.provider, draws=draws,
                                  seed=seed, store=Store(folder / "projections", reads=True))  # fmt: skip
            if not any(not p.refused for p in projector.projections):
                continue
            for _ in range(every):
                asked, began = question(rng, projector), time.perf_counter()
                said = answer(projector, asked)
                line = [
                    asked,
                    said,
                    round(time.perf_counter() - began, 4),
                    len(projector.projections),
                ]
                out.write(canonical(line) + "\n")
                out.flush()


@contextmanager
def asking(drill: Drill, making: tuple, *, every: int = 200):
    """Another program asks about the past all the while. ``making`` is how it makes the night.

    A function of this package, such as ``stretch``, and what to call it
    with besides the ledger.
    """
    import multiprocessing

    stop = drill.folder / "asking"
    stop.touch()
    args = str(drill.folder), making, drill.draws, drill.seed, every
    other = multiprocessing.get_context("spawn").Process(target=_asks, args=args, daemon=True)
    other.start()
    try:
        yield other
    finally:
        stop.unlink(missing_ok=True)
        other.join(60)
        if other.is_alive():
            other.terminate()
    if other.exitcode != 0:
        raise RuntimeError(f"the program that asked ended with {other.exitcode}")


def answers(folder: str | Path) -> list:
    """What was asked during a drill: the question, its answer, seconds and projections by then."""
    path = Path(folder) / "answers.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def _core(a: Action) -> tuple:
    """What an action says, whoever tells it and in whatever revision."""
    return (
        a.key or a.id,
        a.kind,
        a.period,
        a.clock,
        a.side,
        a.points,
        a.actors,
        canonical(dict(a.detail)),
    )


__all__ = ["Coverage", "Drill", "KINDS", "Killed", "Site", "TROUBLES", "Trouble", "Working", "answer",
           "answers", "asking", "damage", "no_room", "question", "small", "stretch"]  # fmt: skip
