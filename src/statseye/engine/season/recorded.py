"""The recorded service as it stood at one moment, as a place to read and issue from.

    from statseye.engine.season import recorded

    recorded.snapshot(".archives/live-nba", ".archives/follow-nba", "work/recorded")
    place = recorded.nba("work/recorded", data=".data/nba")

``snapshot`` copies the service's season ledger and registry and the
follower's ledger into a folder of its own. Each is copied whole, as one
consistent state, by SQLite's own backup from a connection opened
read-only. Nothing is written to their ledgers or their logs, and no file
is made or taken away where they are. A ledger in use is read as one
more reader: like every reader of a SQLite ledger in write-ahead mode, the
service's own included, the copy marks in the ledger's shared-memory index
which state of it it reads. One at rest is read as it lies, and refused if
it was written while it was read. The three
are copied one after another, in a second or so. ``pinned.json`` says when the copy was
begun, where from, the archive the service was made from, and the
watermark each copy stands at.

``open`` makes a place of a snapshot, with the records the service itself
reads, and ``nba`` does so for the NBA. A copy that no longer stands at
its watermark is refused, and so is an archive that is not the one the
service was made from. The place reads no further than the time the copy
was begun. Nothing is brought in: the follower's day lists are not read,
so it holds what the service had brought in by then.
"""

import json
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ...core import instant, stamp
from ...ledger import Ledger
from ..future import Unsupported
from .application import Place
from .timeline import Records, _time

LEDGERS = {"season": ("service", "season.sqlite"), "identity": ("service", "identity.sqlite"),
           "plays": ("follower", "follow.sqlite")}  # fmt: skip
"""Each ledger copied: the folder it is in, by which of the two, and its file."""
BUSY = 5.0
"""How many seconds a copy waits for a ledger held by another program before it is refused."""


class Unsettled(Unsupported):
    """A ledger was between two states as it was read. It may well be read a moment later."""


def _beside(source: Path) -> tuple[bool, bool]:
    """Whether a ledger's log and its shared-memory index are there: both while it is open."""
    return Path(f"{source}-wal").exists(), Path(f"{source}-shm").exists()


def _state(source: Path) -> tuple:
    held = source.stat()
    return held.st_size, held.st_mtime_ns, _beside(source)


def _copy(source: Path, target: Path) -> None:
    """A ledger copied whole, as one state of it, by a connection that cannot write to it.

    One in use, with its log and index beside it, is read as one more reader. One at rest, with
    neither, is read as it lies, so that no log or index is made beside it, and refused if it
    was written while it was read."""
    if not source.is_file():
        raise Unsupported(f"{source} is not there")
    beside = _beside(source)
    if all(beside):
        asked = "mode=ro"
    elif not any(beside):
        asked, before = "immutable=1", _state(source)
    else:
        raise Unsettled(f"{source} has a log without its index, or an index without its log: "
                        "let the program it is of open it again before it is copied")  # fmt: skip
    begun = time.monotonic()

    def waited(status: int, remaining: int, total: int) -> None:
        # Left alone, a copy waits for a ledger held by another program for as long as it is.
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and (
                time.monotonic() - begun > BUSY):  # fmt: skip
            raise sqlite3.OperationalError(f"{source} is held by another program")

    # It waits no time of its own at a step, so that ``waited`` is asked at each.
    held = sqlite3.connect(f"{source.resolve().as_uri()}?{asked}", uri=True, timeout=0)
    try:
        made = sqlite3.connect(target)
        try:
            held.backup(made, progress=waited)
        finally:
            made.close()
    finally:
        held.close()
    if not any(beside) and _state(source) != before:
        target.unlink()
        raise Unsettled(f"{source} was written while it was copied: copy it again")


def _open_ro(source: Path) -> sqlite3.Connection:
    """A connection to a ledger that cannot write to it, made as ``_copy`` makes one."""
    if not source.is_file():
        raise Unsupported(f"{source} is not there")
    beside = _beside(source)
    if not all(beside) and any(beside):
        raise Unsettled(f"{source} has a log without its index, or an index without its log: "
                        "let the program it is of open it again before it is read")  # fmt: skip
    asked = "mode=ro" if all(beside) else "immutable=1"
    return sqlite3.connect(f"{source.resolve().as_uri()}?{asked}", uri=True, timeout=BUSY)


def stands(service: str | Path, follower: str | Path) -> dict:
    """The watermark each of the service's ledgers and the follower's stands at now, read
    without writing to any."""
    folders = {"service": Path(service), "follower": Path(follower)}
    found = {}
    for name, (folder, file) in LEDGERS.items():
        held = _open_ro(folders[folder] / file)
        try:
            found[name] = held.execute("SELECT coalesce(max(id),0) FROM batches").fetchone()[0]
        finally:
            held.close()
    return found


def _stands(path: Path) -> int:
    with Ledger(path) as ledger:
        return ledger.watermark


def snapshot(service: str | Path, follower: str | Path, into: str | Path, *,
             clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> dict:  # fmt: skip
    """The service's ledgers and the follower's, copied into a folder of their own, and pinned.

    The folder is new or empty, and in neither of theirs. What is copied
    is what they held when the copy was begun, or a little more, and the
    place made of it reads no further than that time."""
    folders = {"service": Path(service), "follower": Path(follower)}
    into = Path(into)
    for name, held in folders.items():
        if into.resolve().is_relative_to(held.resolve()):
            raise ValueError(f"{into} is in the {name}'s folder: a snapshot is kept apart")
    if into.exists() and any(into.iterdir()):
        raise ValueError(f"{into} is not empty: a snapshot is made into a folder of its own")
    pin = folders["service"] / "archive.json"
    if not pin.is_file():
        raise Unsupported(f"{folders['service']} has no archive.json: it is no service's folder")
    begun = clock()
    archive = json.loads(pin.read_text())
    for name in ("service", "follower/kept"):
        (into / name).mkdir(parents=True, exist_ok=True)
    marks = {}
    for name, (folder, file) in LEDGERS.items():
        _copy(folders[folder] / file, into / folder / file)
        marks[name] = _stands(into / folder / file)
    if not marks["season"]:
        raise Unsupported(f"{folders['service']} has nothing in its season ledger yet")
    (into / "service" / "archive.json").write_text(json.dumps(archive, indent=1) + "\n")
    pinned = {"copied": stamp(begun), "from": {k: str(v.resolve()) for k, v in folders.items()},
              "archive": archive, "watermarks": marks}  # fmt: skip
    (into / "pinned.json").write_text(json.dumps(pinned, indent=1) + "\n")
    return pinned


def pinned(into: str | Path) -> dict:
    """What a snapshot says of itself."""
    path = Path(into) / "pinned.json"
    if not path.is_file():
        raise Unsupported(f"{into} is no snapshot of a service: it has no pinned.json")
    return json.loads(path.read_text())


def _night(into: Path, archive, *, team, stage, provider):
    """The service's records, from the copies, where each stands at its pin."""
    from . import live

    pin = pinned(into)
    night = live.make(into / "service", into / "follower", archive, team=team, stage=stage,
                      provider=provider)  # fmt: skip
    stands = {"season": night.season.watermark, "identity": night.names.watermark,
              "plays": night.plays.watermark}  # fmt: skip
    if stands != pin["watermarks"]:
        night.close()
        raise ValueError(f"{into} does not stand where it was copied: its ledgers are at "
                         f"{stands}, not {pin['watermarks']}")  # fmt: skip
    return night


class Pinned(Records):
    """A snapshot's records, read no later than they were copied. What came into a copy while
    it was being made is in it, after its pin: it is never read, as of any time."""

    def __init__(self, records: Records, copied: datetime):
        super().__init__(records.competition, records.sources, identity=records.identity)
        self.copied = instant(copied)

    def _by(self, cutoff) -> datetime:
        at = _time(cutoff)
        if at > self.copied:
            raise Unsupported(f"the snapshot was copied at {stamp(self.copied)}: it is read as "
                              f"of then or earlier, not as of {stamp(at)}")  # fmt: skip
        return at

    def read(self, cutoff, watermarks=None):
        return super().read(self._by(cutoff), watermarks)

    def between(self, after, until) -> bool:
        return super().between(after, min(_time(until), self.copied))

    def arrived(self, after, until) -> list:
        return super().arrived(after, (self._by(until[0]), *until[1:]))


def open(into: str | Path, archive, *, team: Callable, stage: Callable, provider,
         note: str = "") -> Place:  # fmt: skip
    """A place of a snapshot: the service's season as it had it when the copy was begun."""
    into = Path(into)
    pin = pinned(into)
    night = _night(into, archive, team=team, stage=stage, provider=provider)
    c = night.records.competition
    night.close()
    copied = instant(pin["copied"])
    return Place(
        c.sport, c.key, f"{c.key} {c.season}, as recorded until {pin['copied'][:16]} UTC",
        note or f"The live service's ledgers as copied at {pin['copied']}, read and never "
        "written. Before the service began, its season is the archive's.",
        _rules(c.sport), provider=provider, start=instant(pin["archive"]["cutoff"]), end=copied,
        open=lambda: Pinned(
            _night(into, archive, team=team, stage=stage, provider=provider).records, copied
        ),
    )  # fmt: skip


def _rules(sport: str):
    from .places import RULES

    return RULES[sport]


def nba(into: str | Path, *, data: str | Path = ".data/nba",
        forecast: str | None = "doubted") -> Place:  # fmt: skip
    """A place of a snapshot of the NBA service, with the archive it was made with.

    ``forecast`` is what ``places.option`` calls the forecast. It is the app's, whatever the
    service was begun with. A watch says which its own is: see ``current.forecast``."""
    from . import nba as archive
    from .night import _team
    from .places import named

    year = int(json.loads(pinned(into)["archive"]["scope"])["season"])
    return open(into, archive.archive(Path(data), year), team=_team,
                stage=lambda id, value: archive.stage(id), provider=named(forecast))  # fmt: skip


__all__ = ["Pinned", "Unsettled", "nba", "open", "pinned", "snapshot", "stands"]
