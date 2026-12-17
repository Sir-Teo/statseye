"""A projector that is left running: it starts again after a crash, says how it is, and asks nobody.

    service = Service("projections/nba", lambda store: Projector(records, provider, store=store))
    with service:
        service.run()

    look("projections/nba").state       # from another program: ok, degraded, failing, silent

Each turn takes in what its supply has brought, projects the season where
there is news or enough time has passed, and writes down how it is. What
goes wrong is put on record once when it begins and once when it ends,
and tried again after a wait that doubles. Nothing that was said is lost
or said twice if the program is killed at any point: what it knows of
the past is what is in its folder.

A supply that asks a source outside this machine needs a ``Permit``: a
file a person wrote, naming the source, for how long, and how often it
may be asked. There is no such supply in this package. Without a permit
one is refused before its first request, and when a permit runs out the
asking stops and the projecting goes on from what is there.
"""

import json
import os
import shutil
import signal
import subprocess
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core import Scope, canonical, identifier, instant, parse_json, stamp
from .. import chain
from ..chain import Chain
from ..future import Unsupported
from ..grammar import FACT as ACTION
from ..health import spread
from ..intake import CURSOR
from .timeline import Projection, Projector, Store, _write

FORMAT = 2
_EVER = datetime.max.replace(tzinfo=UTC)
MEASURES = "measures.jsonl"
STATES = ("ok", "degraded", "failing", "silent", "stopped", "none")


@dataclass(frozen=True, slots=True)
class Pace:
    """How often things are done, in seconds."""

    turn: float = 5.0
    """Between looks at what has come in."""
    gap: float = 10.0
    """Between projections, however much comes in."""
    every: float = 300.0
    """Before another projection without any news, since silence and lateness are news too."""
    wait: float = 5.0
    """After a first failure. It doubles with each one after."""
    most: float = 600.0
    """The longest such wait."""
    silent: float = 60.0
    """Without a sign of life before another program calls this one silent."""

    def __post_init__(self):
        if not all(v > 0 for v in asdict(self).values()) or self.wait > self.most:
            raise ValueError("every time is above zero, and wait is no more than most")

    def bound(self, *, poll: float = 0.0, projection: float = 0.0) -> float:
        """The longest that news waits for a projection that counts it, while nothing fails.

        It is given for the longest that a poll and a projection take.
        News can just miss one projection and wait out the gap, and then
        the turn and the poll before the next.
        """
        return self.gap + self.turn + 2 * poll + projection


# What brings the news.


class Kept:
    """Ledgers that something else fills. Nothing is done but to read them."""

    name, asks = "ledgers filled elsewhere", False

    def poll(self, now: datetime) -> int:
        return 0


class Replay:
    """A recorded night brought in again, each fact at the time it arrived.

    ``into`` is a ledger of the service's own. What it holds already is
    not brought again, so a replay goes on from where it was stopped.
    """

    name, asks = "replay", False

    def __init__(self, recorded, into, scope: Scope):
        # Every version there ever was, since a play that was corrected was once told otherwise.
        self.facts = list(recorded.view(scope).changes(_EVER))
        self.into = into
        held = list(into.view(scope).changes(_EVER))
        self.n = len(held)
        if held != self.facts[: self.n]:
            raise ValueError("this ledger holds something other than the start of the replay")

    def poll(self, now: datetime) -> int:
        upto = self.n
        while upto < len(self.facts) and self.facts[upto].received_at <= now:
            upto += 1
        new = upto - self.n
        if new:
            self.into.append(self.facts[self.n : upto], provenance={"replay": stamp(now)})
            self.n = upto
        return new


@dataclass(frozen=True)
class Permit:
    """A person's leave to ask one source, for a time and no more often than it says.

    It is read from a file and is never written by this package.
    """

    source: str
    by: str
    given: datetime
    until: datetime
    seconds: float
    """The least time between two requests."""
    purpose: str

    def __post_init__(self):
        for name in ("source", "by", "purpose"):
            identifier(getattr(self, name))
        for name in ("given", "until"):
            object.__setattr__(self, name, instant(getattr(self, name)))
        if type(self.seconds) not in (int, float) or not self.seconds >= 1:
            raise ValueError("a source is asked at most once a second")
        if not self.given < self.until:
            raise ValueError("a permit ends after it is given")

    @classmethod
    def read(cls, path: str | Path) -> "Permit":
        body = parse_json(Path(path).read_text(encoding="utf-8"))
        wanted = {"source", "by", "given", "until", "seconds", "purpose"}
        if not isinstance(body, dict) or set(body) != wanted:
            raise ValueError(f"a permit holds exactly {', '.join(sorted(wanted))}")
        return cls(**body)

    def refuses(self, source: str, now: datetime) -> str | None:
        """Why a source may not be asked now, or None where it may."""
        if source != self.source:
            return f"the permit is for {self.source}, not for {source}"
        if now < self.given:
            return f"the permit begins on {stamp(self.given)}"
        if now >= self.until:
            return f"the permit ran out on {stamp(self.until)}"
        return None


# Being the only one.


class Busy(RuntimeError):
    """Another program runs a service in this folder."""


class Damaged(ValueError):
    """A file of the folder is not what was written."""


class _Lock:
    """Held while a service runs. The system lets go of it when the program ends, however it ends."""

    def __init__(self, path: Path):
        import fcntl

        self._file = path.open("a")
        try:
            fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            raise Busy(f"another program runs the service in {path.parent}") from None

    def free(self) -> None:
        self._file.close()


# What went wrong.


class Record(Chain):
    """Incidents, one to a line."""

    def say(self, at: datetime, kind: str, about: str, why: str = "") -> None:
        self.add({"at": stamp(at), "kind": kind, "about": about, "why": why})


# The service.


class Service:
    """Turns of one projector in one folder, with one program at a time.

    ``make`` is called with the folder's store and gives the projector.
    It is called again after a failure, so that what is in memory never
    runs ahead of what is on disk. ``clock`` and ``sleep`` can be given
    to run through recorded time.
    """

    def __init__(
        self, folder: str | Path, make: Callable[[Store], Projector], *, supply=None,
        permit: Permit | None = None, pace: Pace = Pace(), clock: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] = time.sleep, most: int = 2**30,
    ):  # fmt: skip
        self.folder, self.make, self.pace, self.most = Path(folder), make, pace, most
        self.supply, self.permit = supply or Kept(), permit
        self.clock, self.sleep = clock or (lambda: datetime.now(UTC)), sleep
        self.failed = {"supply": 0, "projection": 0}
        """Failures in a row."""
        self.alerts: dict[str, dict] = {}
        """What is wrong now: since when, and why."""
        self._again = {"supply": None, "projection": None}
        self._why = {"supply": None, "projection": None}
        self._asked: datetime | None = None
        self._projector: Projector | None = None
        self._lock = self._record = None
        self._unsaid: list[tuple] = []
        """Incidents there was no room to write down yet."""
        self._stop = False
        self._polled, self._fails, self._first = 0.0, False, True
        # One that does not say whether it asks anybody is taken to.
        self.asks = getattr(self.supply, "asks", True) is not False
        if self.asks:
            now = self.clock()
            why = "there is no permit" if permit is None else permit.refuses(supply.name, now)
            if why:
                raise Unsupported(
                    f"{self.supply.name} asks a source outside this machine, and {why}. "
                    "A person has to write one"
                )

    # Starting and stopping.

    def __enter__(self) -> "Service":
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = _Lock(self.folder / "lock")
        try:
            now = self.clock()
            self._record = Record(self.folder / "incidents.jsonl")
            said, lost = list(self._record.lines), None
            try:
                before = _status(self.folder)
            except Damaged as why:
                before, lost = None, why
            # From the log, which is written before the status that repeats it.
            for line in said:
                if line["kind"] == "wrong":
                    told = {"about": line["about"], "why": line["why"], "since": line["at"]}
                    self.alerts[line["about"]] = told
                elif line["kind"] == "over":
                    self.alerts.pop(line["about"], None)
            if before is not None and before["asked"]:
                # Kept, so that a source is not asked more often for a restart.
                self._asked = instant(before["asked"])
            self.started, self._waking = now, time.perf_counter()
            self._down = None if before is None else (now - instant(before["beat"])).total_seconds()
            own = [line for line in said if line["about"] == "service"]
            if not own or own[-1]["kind"] == "stopped":
                self._after = "stop" if own else None
                self._record.say(now, "started", "service", "" if lost is None else str(lost))
            else:
                self._after = "crash"
                beat = said[-1]["at"] if before is None else before["beat"]
                why = f"it ended without a word. Its last sign of life was at {beat}"
                why += "" if lost is None else f". {lost}"
                self._record.say(now, "recovered", "service", why)
            if before is not None:
                self._restore(before, now)
            elif lost is not None:
                self._lost(now)
            self._beat(now)
        except BaseException:
            self._lock.free()
            raise
        return self

    def __exit__(self, kind, why, trace) -> None:
        try:
            if kind is None or issubclass(kind, (KeyboardInterrupt, SystemExit)):
                now = self.clock()
                self._say(now, "stopped", "service")
                self._beat(now, "stopped")
        finally:
            self._projector = None
            self._lock.free()

    def stop(self, *_) -> None:
        """Finish the turn under way and go no further."""
        self._stop = True

    def run(self, until: datetime | None = None) -> None:
        """Turn after turn, until told to stop or until a time."""
        held = {}
        try:
            for name in (signal.SIGTERM, signal.SIGINT):
                held[name] = signal.signal(name, self.stop)
        except ValueError:
            pass  # Only a program's first thread is told of signals.
        try:
            while not self._stop:
                self.turn()
                now = self.clock()
                if until is not None and now >= until:
                    return
                left = self.pace.turn if until is None else (until - now).total_seconds()
                self.sleep(min(self.pace.turn, left))
        finally:
            for name, what in held.items():
                signal.signal(name, what)

    # One turn.

    def turn(self) -> Projection | None:
        """Take in what there is, project if it is time to, and say how things are."""
        if self._record is None:
            raise RuntimeError("enter the service first: with service:")
        began = self.clock()
        self._take(began)
        # Read again. Asking takes time, and what it brought came after it began.
        now = self.clock()
        self._polled = max(self._polled, (now - began).total_seconds())
        made = self._project(now)
        self._beat(self.clock())
        return made

    def _take(self, now: datetime) -> None:
        if not self._ready("supply", now):
            return
        if self.asks:
            why = self.permit.refuses(self.supply.name, now)
            self._alert(now, "permit", why)
            if why or (
                self._asked is not None
                and (now - self._asked).total_seconds() < self.permit.seconds
            ):
                return
            # On record before the request, so that one that fails or kills the program counts.
            before, self._asked = self._asked, now
            if not self._beat(now):
                self._asked = before
                return
        try:
            self.supply.poll(now)
        except Exception as why:
            self._fail("supply", self.clock(), why)
        else:
            self._mend("supply", self.clock())

    def _project(self, now: datetime) -> Projection | None:
        if not self._ready("projection", now):
            return None
        try:
            again, projector = self._projector is None, self.projector
            if again and projector.projections:
                # What the last one flagged may not have been put on record before a crash.
                self._flags(now, projector.projections[-1])
            why = self._due(projector, now)
            before = projector.projections[-1] if projector.projections else None
            made = projector.at(now) if why else None
        except Exception as error:
            # Made again from what is on disk, which memory may have run ahead of.
            self._projector = None
            self._fail("projection", self.clock(), error)
            return None
        self._mend("projection", now)
        if made is not None:
            self._flags(now, made)
            self._measure(projector, before, made)
        return made

    def _measure(self, projector: Projector, before: Projection | None, made: Projection) -> None:
        """Write down what this projection took and how old the news was that it counted.

        These are no evidence of anything but the service itself. They
        are not bound to one another, and one that cannot be written is lost.
        """
        done, record = self.clock(), made.record
        took = max(sum(made.cost.values()), (done - made.at).total_seconds())
        then = None if before is None else (before.at, before.record["watermarks"])
        news = projector.records.arrived(then, (made.at, record["watermarks"]))
        # That a list was looked at says nothing about a game.
        news = [n for n in news if n[1] != CURSOR]
        waits = Counter(round((done - at).total_seconds(), 1) for at, *_ in news)
        bound = self.pace.bound(poll=self._polled, projection=took)
        unsettled = [f.fixture or f.kind for f in made.flags if f.kind == "differs"]
        ties = [a[3] for kept in record["chances"].values() for a in kept.values()]
        body = {
            "at": record["at"],
            "done": stamp(done),
            "took": round(took, 3),
            "polled": round(self._polled, 3),
            # A first one counts what was there before there was a service.
            "waits": [] if before is None else sorted(waits.items()),
            "bound": round(bound, 3),
            "hindered": self._fails or self._first,
            "corrections": sum(
                r > 1 and kind in (ACTION, "result") for _, kind, r in news) if before else 0,
            "age": {id: round((made.at - instant(g["heard"])).total_seconds(), 1)
                    for id, g in record["live"].items()},
            "unsettled": sorted(set(unsettled)),
            "open": max(ties, default=None),
            "refused": record["refused"] is not None,
            "memory": memory(),
            "free": shutil.disk_usage(self.folder).free,
        }  # fmt: skip
        if self._first:
            body["after"] = self._after
            body["down"] = self._down
            body["waking"] = round(time.perf_counter() - self._waking, 3)
        self._polled, self._fails, self._first = 0.0, False, False
        try:
            _note(self.folder / MEASURES, body)
        except OSError:
            pass

    @property
    def projector(self) -> Projector:
        if self._projector is None:
            self._projector = self.make(Store(self.folder / "projections", most=self.most))
            if self._projector.store is None:
                raise ValueError("make the projector with the store it is given")
        return self._projector

    def _due(self, projector: Projector, now: datetime) -> str | None:
        """Why there should be a projection now, or None."""
        if not projector.projections:
            return "it is the first"
        last = projector.projections[-1]
        since = (now - last.at).total_seconds()
        if since < 0:
            raise ValueError(f"the clock says {stamp(now)}, and the last projection was later")
        if since < self.pace.gap:
            return None
        if canonical(list(projector.records.watermarks())) != canonical(last.record["watermarks"]):
            return "there is news"
        if projector.records.between(last.at, now):
            # It was in the ledger by then, and its time had not come.
            return "there is news"
        return "it is time" if since >= self.pace.every else None

    # How things are.

    def _ready(self, what: str, now: datetime) -> bool:
        return self._again[what] is None or now >= self._again[what]

    def _fail(self, what: str, now: datetime, error: Exception) -> None:
        self.failed[what] += 1
        self._fails = True
        wait = min(self.pace.wait * 2 ** (self.failed[what] - 1), self.pace.most)
        self._again[what] = now + timedelta(seconds=wait)
        self._why[what] = f"{type(error).__name__}: {error}"[:500]
        # The wait is on disk before anything is said of it, so that no restart cuts it short.
        self._beat(now)
        self._alert(now, what, self._why[what])

    def _mend(self, what: str, now: datetime) -> None:
        if self.failed[what]:
            self.failed[what], self._again[what], self._why[what] = 0, None, None
            self._beat(now)
        self._alert(now, what, None)

    def _lost(self, now: datetime) -> None:
        """How long it was to wait is not known any more, so it is as long as any may be."""
        self._asked = now if self.asks else None
        for what in self.failed:
            if what in self.alerts:
                self.failed[what], self._why[what] = 1, self.alerts[what]["why"]
                self._again[what] = now + timedelta(seconds=self.pace.most)

    def _restore(self, before: Mapping, now: datetime) -> None:
        """What was failing goes on waiting as long as it would have, and no longer than any may."""
        for what in self.failed:
            self.failed[what], again = before["failed"][what], before["again"][what]
            self._why[what] = before["because"][what]
            if again is not None:
                most = now + timedelta(seconds=self.pace.most)
                self._again[what] = min(instant(again), most)
            if self.failed[what]:
                self._alert(now, what, self._why[what])

    def _alert(self, now: datetime, about: str, why: str | None) -> None:
        """Put on record when something begins to be wrong and when it no longer is."""
        if why is None:
            if self.alerts.pop(about, None) is not None:
                self._say(now, "over", about)
        elif about not in self.alerts:
            self.alerts[about] = {"about": about, "why": why, "since": stamp(now)}
            self._say(now, "wrong", about, why)
        else:
            self.alerts[about]["why"] = why

    def _say(self, *incident) -> None:
        """Put an incident on record, after those there was no room for before."""
        self._unsaid.append(incident)
        try:
            while self._unsaid:
                self._record.say(*self._unsaid[0])
                del self._unsaid[0]
        except OSError:
            pass  # Told again when the next is, or at the next sign of life.

    def _flags(self, now: datetime, made: Projection) -> None:
        told = {f"{f.kind}:{f.fixture}" if f.fixture else f.kind: f.why for f in made.flags}
        for about in [
            a for a in self.alerts if a not in ("supply", "projection", "permit", "disk")
        ]:
            if about not in told:
                self._alert(now, about, None)
        for about, why in told.items():
            self._alert(now, about, why)

    def _beat(self, now: datetime, state: str = "running") -> bool:
        """Write down how things are, and say whether it could be done."""
        try:
            self._sign(now, state)
        except OSError as why:
            self._alert(now, "disk", f"nothing can be written: {why}")
            return False
        if "disk" in self.alerts:
            self._alert(now, "disk", None)
            self._sign(now, state)
        elif self._unsaid:
            self._say(*self._unsaid.pop())
        return True

    def _sign(self, now: datetime, state: str) -> None:
        last = None
        if self._projector is not None and self._projector.projections:
            p = self._projector.projections[-1]
            last = {"id": p.id, "at": p.record["at"], "refused": p.refused}
        else:
            try:
                before = _status(self.folder)
            except Damaged:
                before = None
            last = before and before["last"]
        body = {
            "format": FORMAT,
            "state": state,
            "beat": stamp(now),
            "started": stamp(self.started),
            "silent_after": self.pace.silent + max(self.pace.turn, 0),
            "supply": {"name": self.supply.name, "asks": self.asks},
            "asked": self._asked and stamp(self._asked),
            "permit_until": self.permit and stamp(self.permit.until),
            "failed": dict(self.failed),
            "again": {k: v and stamp(v) for k, v in self._again.items()},
            "because": dict(self._why),
            "alerts": sorted(self.alerts.values(), key=lambda a: (a["since"], a["about"])),
            "last": last,
        }
        _write(self.folder / "status.json", (canonical(body) + "\n").encode())


# Looking on from outside.


@dataclass(frozen=True)
class Look:
    """How a service is, from its folder alone. Looking changes nothing in it."""

    state: str
    """``ok``, ``degraded`` with something wrong in the news or the projection, ``failing`` at
    its work, ``silent`` with no sign of life, ``stopped``, or ``none`` where there is no service."""
    why: tuple[str, ...] = ()
    status: Mapping = field(default_factory=dict)
    projections: int = 0
    refused: int = 0
    starts: int = 0
    crashes: int = 0
    seconds: Mapping | None = None
    """How long projections took, from least to most."""
    latest: Mapping | None = None
    """The last projection that was made, as it is on record."""

    @property
    def well(self) -> bool:
        return self.state == "ok"

    def to_dict(self) -> dict:
        return {k: v if not isinstance(v, tuple) else list(v) for k, v in asdict(self).items()}

    def __str__(self):
        lines = [self.state + (f", last sign of life {self.status['beat']}" if self.status else "")]
        lines += [f"  {text}" for text in self.why]
        if self.status:
            lines.append(f"  {self.projections} projections, {self.refused} refused, "
                         f"{self.starts} starts, {self.crashes} after a crash")  # fmt: skip
        if self.seconds:
            lines.append(f"  a projection takes {self.seconds['median']:.2f} seconds, "
                         f"95 in 100 within {self.seconds['p95']:.2f}")  # fmt: skip
        return "\n".join(lines)


def look(folder: str | Path, now: datetime | None = None) -> Look:
    """How the service in a folder is doing. Safe while it runs, and reads only."""
    folder, now = Path(folder), datetime.now(UTC) if now is None else instant(now)
    try:
        status = _status(folder)
    except Damaged as why:
        return Look("failing", (str(why),))
    if status is None:
        return Look("none", ("there is no service here",))
    broken, logs = [], []
    for name in ("incidents.jsonl", "projections/timeline.jsonl"):
        try:
            logs.append(chain.read(folder / name)[0])
        except ValueError as error:
            logs.append([])
            broken.append(str(error))
    incidents, made = logs
    good = [line for line in made if not line["record"]["refused"]]
    why = [f"{a['about']}: {a['why']}, since {a['since']}" for a in status["alerts"]] + broken
    quiet = (now - instant(status["beat"])).total_seconds()
    if status["state"] == "stopped":
        # One that was stopped in good order has logs that can be read.
        state = "failing" if broken else "stopped"
    elif quiet > status["silent_after"]:
        state = "silent"
        why.insert(0, f"nothing was heard of it for {timedelta(seconds=round(quiet))}")
    elif (
        broken
        or any(status["failed"].values())
        or any(a["about"] == "disk" for a in status["alerts"])
    ):
        state = "failing"
    else:
        state = "degraded" if why else "ok"
    starts = [i for i in incidents if i["kind"] in ("started", "recovered")]
    return Look(
        state=state,
        why=tuple(why),
        status=status,
        projections=len(made),
        refused=len(made) - len(good),
        starts=len(starts),
        crashes=sum(i["kind"] == "recovered" for i in starts),
        seconds=spread(sum(line["cost"].values()) for line in made),
        latest=good[-1]["record"] if good else None,
    )


def incidents(folder: str | Path) -> tuple[dict, ...]:
    """Everything that went wrong in a service and when it was over, in order."""
    found, _ = chain.read(Path(folder) / "incidents.jsonl")
    return tuple({k: i[k] for k in ("at", "kind", "about", "why")} for i in found)


def _status(folder: Path) -> dict | None:
    path = Path(folder) / "status.json"
    if not path.is_file():
        return None
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise Damaged(f"{path} cannot be read") from None
    if not isinstance(body, dict):
        raise Damaged(f"{path} is not what was written")
    if body.get("format") != FORMAT:
        raise ValueError(f"{path} is of another format")
    return body


def _note(path: Path, body: Mapping) -> None:
    """Add a line. One cut short before it is left alone on its own line, for a reader to skip."""
    with path.open("a+b") as file:
        size = file.seek(0, 2)
        if size:
            file.seek(size - 1)
            start = b"" if file.read(1) == b"\n" else b"\n"
        else:
            start = b""
        file.write(start + canonical(body).encode() + b"\n")


def measures(folder: str | Path) -> tuple[dict, ...]:
    """What the service wrote down of itself at each projection, in order."""
    path, found = Path(folder) / MEASURES, []
    if path.is_file():
        for text in path.read_bytes().split(b"\n"):
            try:
                found.append(parse_json(text.decode()))
            except ValueError:
                continue  # Cut short, or the end.
    return tuple(found)


def memory() -> float | None:
    """The megabytes this program holds now, or None where the system does not say."""
    try:
        told = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True, timeout=5
        )
        return round(int(told.stdout) / 1024, 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# Recorded time.


class Turned:
    """A clock for recorded time. Sleeping is what moves it."""

    def __init__(self, at: datetime):
        self.at = instant(at)

    def __call__(self) -> datetime:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


def rehearsal(folder: str | Path, *, draws: int = 2_000, seed: int = 42, pace: Pace | None = None):
    """A service over an invented night, in a folder of its own, and the night.

    Started again on the same folder it goes on from where it was.
    """
    from dataclasses import replace

    from ...ledger import Ledger
    from . import synthetic
    from .night import invented
    from .timeline import Records

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    recorded = Ledger(":memory:")
    night = invented(recorded, synthetic.four(), games=2)
    own = Ledger(folder / "heard.sqlite")
    rules = night.records.competition
    records = Records(rules, [replace(s, ledger=own) for s in night.records.sources])
    before = _status(folder)
    # Recorded time goes on from the last thing that was done in it.
    times = [night.start - timedelta(minutes=5)]
    times += [] if before is None else [instant(before["beat"])]
    times += [instant(b["provenance"]["replay"]) for b in own.batches()]
    made, _ = chain.read(folder / "projections" / "timeline.jsonl")
    times += [instant(line["record"]["at"]) for line in made[-1:]]
    clock = Turned(max(times))
    supply = Replay(recorded, own, Scope(rules.sport, rules.key, rules.season))
    service = Service(
        folder, lambda store: Projector(records, night.provider, draws=draws, seed=seed, store=store),
        supply=supply, pace=pace or Pace(turn=30.0, gap=60.0, every=600.0, wait=30.0, silent=120.0),
        clock=clock, sleep=clock.sleep,
    )  # fmt: skip
    return service, night


__all__ = [
    "Busy", "Damaged", "Kept", "Look", "Pace", "Permit", "Replay", "Service", "Turned",
    "incidents", "look", "measures", "rehearsal",
]  # fmt: skip
