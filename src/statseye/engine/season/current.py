"""Predictions kept current from a running service, read only, in a folder of their own.

    from statseye.engine.season import recorded
    from statseye.engine.season.current import Watch

    watch = Watch(".archives/live-nba", ".archives/follow-nba", "work/current",
                  opener=lambda into: recorded.nba(into))
    watch.tick()      # where the service stands; where anything came in, predict again
    watch.status()    # each answer: when it was made, from what, and whether it is current
    watch.coverage()  # every game watched: what was there for it before it started

Each tick reads the watermark of each of the service's ledgers and of the
follower's, without writing to any. A new prediction is made where:

- they moved since the last prediction;
- the day turned;
- a game it names began since, as what is known of a game changes with its
  start, whether or not anything is heard of it;
- a player forecast came due, by the game's start and the frozen model's
  lead time, or the forecasts given changed;
- the last prediction is ``REFRESH`` old, or its editions no longer read back.

To predict, the watch pins the ledgers: it copies them, read only, into a pin
of its own, as ``recorded.snapshot`` does. The watermarks read before the
copy, those read after it and those of the copies must be the same. Where the
service wrote meanwhile, the watch copies again, up to ``TRIES`` times; after
that it says the pin could not be made, and predicts nothing from a mix of
two states.

A service that cannot be read for a moment, as when another program holds one
of its ledgers, is read again, up to ``TRIES`` times. After that the tick is
written down with what failed and where, and the next one tries again. Until
the service is read, the last prediction is kept and said to be stale. What
no wait puts right, as where a folder is no service's, is written down, and
before the first prediction it is raised too, which stops the watch.

From one pin, as of the time it was taken, it predicts:

``tonight``
    every game of the day, by the competition's clock: forecast, under way,
    over, or why not, with its players where they were projected;
``tomorrow``
    every game of the next day, the same way;
``season``
    each team's chances, and what each of tonight's results does to them;
``players``
    the frozen player forecasts of both days, kept apart from the seasons.

The first three come from one simulation, which each names, so any two
chances read together are from the same draws. The players' come from a model
of their own, which they name.

Each prediction is kept with the watermarks and cutoff it was made from, so
the same inputs read again give the same editions. The editions are kept in
``editions/``, read back, and only then is the prediction said to be there,
at the time taken then. Every tick is written down in ``checks.jsonl``, with
where the service stood, what was made, or why nothing was.

``status`` is read as of a time, from what had been written by then: now, where
none is given, or the end of a replay. For each answer it says:

- when it was calculated and from what;
- when it was there;
- whether it is still current, or why not: newer input not yet taken in, the
  day turned, a game began, too old, no check since, or the service not read
  since;
- why it is unavailable, where it is: no season, no player projected, or an
  edition that no longer reads back as it was made;
- for each game, since when its prediction has been what it is.

Players are told by day: how many of its games are projected, why the others
are not, and when the next is due. A tick stopped after its prediction was
kept and before it was written down leaves the prediction there, and is
counted as unfinished.

An answer that is unavailable is shown beside the last one that was not,
which is never said to be current. ``delivery`` counts the ticks and
predictions, the pins refused, the failures and the times the service could
not be read. For every prediction that took in something new, it gives how
long it took from the newest thing received to the prediction being there. It
lists the spans with no check and those with no reading, and how long after
each the predictions were current again. ``coverage`` counts, for every
distinct game watched, what was there before it started.

A watch on a clock of its own is a replay: what it says was there by a time
is what a watch running then would have had, not what one did, and every
count of it says so.

A watch begins in a new or empty folder, outside the service's and the
follower's and holding neither. It takes away only what it made: of its pins,
those it claimed, by their own files. Nothing is written to the service's
ledgers or to the follower's. Nothing is
asked of any source, nothing is graded, and nothing learns anything.
"""

import hashlib
import json
import os
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from ...core import canonical, digest, instant, stamp
from . import recorded
from .application import Application
from .edition import Editions, edition
from .frozen import NOT_YET, PROJECTED, UNCOVERED, Frozen
from .horizons import UNAVAILABLE
from .issue import _compact, _load, _once

TRIES = 3
"""How many times the service is read or copied, where it cannot be or it writes meanwhile,
before the tick is written down as failed."""
KEEP = 2
"""How many pins are kept. Each prediction keeps the watermarks it was made from."""
REFRESH = timedelta(minutes=30)
"""How old a prediction may grow from the same inputs before it is made again."""
GAP = timedelta(minutes=10)
"""How long with no check counts as a time the watch was not running."""
ENDED = timedelta(days=2)
"""How far back from its cutoff a prediction lists the games whose result it holds."""
DRAWS, SEED = 4_000, 42
ANSWERS = ("tonight", "tomorrow", "season", "players")
FORMAT = 2
CALLED_OFF = ("postponed", "canceled", "cancelled")
TRANSIENT = (sqlite3.OperationalError, recorded.Unsettled, OSError)
"""What may be over by the next try: a ledger held, or between two states, or a disk not there."""
NOTHING = "nothing came in since the last prediction"
MOVING = "while it was copied"


class Watched:
    """What a watch wrote in its folder, read and never written: every prediction as it was
    made, every tick, and how each answer stands as of a time. A reader needs nothing but the
    folder. ``clock`` is for a replay still being made; with none, one is read as of its end."""

    def __init__(self, folder: str | Path, *, clock: Callable[[], datetime] | None = None):
        self.folder, self.clocked = Path(folder), clock is not None
        self.clock = clock or (lambda: datetime.now(UTC))
        self.store = Editions(self.folder / "editions")

    def _kept(self) -> dict:
        """The terms the folder was watched on, which every reader of it reads by, so that all
        say the same of it."""
        path = self.folder / "watch.json"
        if not path.exists():
            raise ValueError(f"{self.folder} is no watch's folder: it has no watch.json")
        found = _load(path)
        if found.get("format") != FORMAT:
            raise ValueError(f"{self.folder} was watched in another format, "
                             f"{found.get('format')}: this reads {FORMAT}")  # fmt: skip
        return found

    def made(self, until: datetime | None = None) -> list[dict]:
        """Every prediction written by a time, the earliest first."""
        found = []
        folder = self.folder / "made"
        for path in sorted(folder.glob("*.json")) if folder.exists() else []:
            r = _load(path)
            if path.stem != r["name"]:
                raise ValueError(f"{path} is not the prediction its name says")
            if until is None or instant(r["written"]) <= instant(until):
                found.append(r)
        return found

    def checks(self, until: datetime | None = None) -> list[dict]:
        """Every tick written down by a time, the earliest first. A last line not written whole,
        as a tick was stopped while writing it, is not one."""
        path = self.folder / "checks.jsonl"
        if not path.exists():
            return []
        found = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                c = json.loads(line)
            except ValueError:
                continue
            if until is None or instant(c["written"]) <= instant(until):
                found.append(c)
        return found

    def _last(self) -> dict | None:
        """The latest prediction, reading no other."""
        found = sorted((self.folder / "made").glob("*.json"))
        return _load(found[-1]) if found else None

    def _at(self, as_of: datetime | str | None) -> datetime:
        """The one time everything is read as of: the one given; or now, by the watch's clock;
        or, of a replay read by no clock of its own, when the last of it was written."""
        if as_of is not None:
            return instant(as_of)
        if self.clocked or not self._kept()["replay"]:
            return instant(self.clock())
        written = [instant(x["written"]) for x in (*self.made(), *self.checks())]
        return max(written, default=instant(self.clock()))

    def served(self, r: Mapping, name: str) -> str | None:
        """Why one answer of a prediction cannot be served as it was made, or None: each edition
        it is from must be there, read back whole, and be the one the prediction names, of its
        cutoff, day, simulation and games."""
        for day in {"season": ("tonight",), "players": ("tonight", "tomorrow")}.get(name, (name,)):
            a = r["answers"][day]
            try:
                e = self.store.read(r["sport"], r["competition"], a["edition"])
            except (KeyError, ValueError, OSError) as why:
                return f"its edition {a['edition']} does not read back: {_said(why)}"
            if (e["as_of"], e["for"], e["simulation"]) != (
                    r["inputs"]["cutoff"], a["day"], a["simulation"]) or {
                    g["id"]: _digest(g) for g in e["games"]} != {
                    id: g["digest"] for id, g in a["games"].items()}:  # fmt: skip
                return f"its edition {a['edition']} is not the one this prediction was made with"
        return None

    def status(self, as_of: datetime | str | None = None) -> dict:
        """Each answer as of a time, from what had been written by then, by the terms the
        folder was watched on: see the module."""
        kept, at = self._kept(), self._at(as_of)
        return status(self.made(at), self.checks(at), at,
                      refresh=timedelta(seconds=kept["refresh"]),
                      gap=timedelta(seconds=kept["gap"]), served=self.served)  # fmt: skip

    def coverage(self, as_of: datetime | str | None = None) -> dict:
        """Every distinct game watched, from what had been written by a time: see
        ``coverage``."""
        kept, at = self._kept(), self._at(as_of)
        return {"as_of": stamp(at), **coverage(self.made(at), replay=kept["replay"])}


class Watch(Watched):
    """Predictions kept current from one service, read only, in a folder of their own.

    ``opener`` makes a place of a pin, as ``recorded.nba`` does; ``frozen``
    is the frozen player forecasts, where there are any, or a function that
    gives them, called at each tick, as ``frozen.reread`` makes. A watch
    given a clock is a replay unless ``replay`` says otherwise. The terms,
    with ``refresh`` and ``gap``, are fixed when the watch first ticks in its
    folder: a later tick on other terms is refused, and every reader of the
    folder reads by them.
    """

    def __init__(self, service: str | Path, follower: str | Path, folder: str | Path, *,
                 opener: Callable[[Path], object],
                 frozen: Frozen | Callable[[], Frozen] | None = None, draws: int = DRAWS,
                 seed: int = SEED, clock: Callable[[], datetime] | None = None,
                 replay: bool | None = None, tries: int = TRIES, keep: int = KEEP,
                 refresh: timedelta = REFRESH, gap: timedelta = GAP):  # fmt: skip
        super().__init__(folder, clock=clock)
        self.service, self.follower = Path(service), Path(follower)
        for name, held in (("service", self.service), ("follower", self.follower)):
            if self.folder.resolve().is_relative_to(held.resolve()):
                raise ValueError(f"{self.folder} is in the {name}'s folder: a watch keeps its "
                                 "own")  # fmt: skip
            if held.resolve().is_relative_to(self.folder.resolve()):
                raise ValueError(f"{self.folder} holds the {name}'s folder: a watch keeps its "
                                 "own")  # fmt: skip
        if tries < 1 or keep < 1:
            raise ValueError("a watch copies at least once, and keeps at least one pin")
        self.opener, self.frozen, self.draws, self.seed = opener, frozen, draws, seed
        self.replay = clock is not None if replay is None else replay
        self.tries, self.keep, self.refresh, self.gap = tries, keep, refresh, gap
        self._projections: Frozen | None = None
        self._alone = False

    # Terms.

    def _terms(self) -> dict:
        return {"service": str(self.service.resolve()), "follower": str(self.follower.resolve()),
                "draws": self.draws, "seed": self.seed, "replay": self.replay,
                "refresh": self.refresh.total_seconds(), "gap": self.gap.total_seconds(),
                "format": FORMAT}  # fmt: skip

    def _kept(self) -> dict:
        """The terms the folder was watched on; or, before any tick, this watch's own."""
        return super()._kept() if (self.folder / "watch.json").exists() else self._terms()

    def _begin(self, now: datetime) -> None:
        path, terms = self.folder / "watch.json", self._terms()
        if not path.exists():
            others = [x.name for x in self.folder.iterdir()] if self.folder.exists() else []
            others = sorted(x for x in others if x != ".DS_Store" and not x.startswith(
                f".{path.name}."))  # fmt: skip
            if others:
                raise ValueError(f"{self.folder} is no watch's and not empty: it holds "
                                 f"{', '.join(others[:3])}. A watch begins in a new or empty "
                                 "folder")  # fmt: skip
            begun = {"started": stamp(now), **terms}
            _once(path, {**begun, "id": digest(canonical(begun))[:16]})
        found = _load(path)
        if {k: found.get(k) for k in terms} != terms:
            raise ValueError(f"{self.folder} watches on other terms, begun {found['started']}: "
                             "give its service, follower, draws, seed, clock, refresh and "
                             "gap")  # fmt: skip
        self.id = found["id"]

    @contextmanager
    def _only(self) -> Iterator[None]:
        """The only watch in its folder while it ticks, so that a pin left unfinished is one no
        other is making. The system lets go of it when the program ends, however it ends."""
        import fcntl

        if self._alone:
            yield
            return
        with (self.folder / "lock").open("a") as held:
            try:
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ValueError(f"another watch runs in {self.folder}") from None
            self._alone = True
            try:
                yield
            finally:
                self._alone = False

    # Ticking.

    def tick(self) -> dict:
        """Read where the service stands, and predict again where anything came in, the day
        turned, a player forecast came due or the last prediction is old. Says what it did,
        and writes it down."""
        now = instant(self.clock())
        self._begin(now)
        with self._only():
            return self._tick(now)

    def _tick(self, now: datetime) -> dict:
        told = {"at": stamp(now), "watermarks": None, "players": None, "players_why": None,
                "because": [], "made": None, "why": None, "stage": None, "retried": []}  # fmt: skip
        last = self._last()
        told |= self._known(now)
        stage = "read"
        try:
            told["watermarks"] = marks = self._read(told)
            told["because"] = self._because(last, marks, told["players"], now)
            if not told["because"]:
                return self._check(told | {"why": NOTHING})
            stage = "copy"
            pin, into = self._pin(now, told)
            told["watermarks"] = pin["watermarks"]
            stage = "predict"
            try:
                record = self._predict(now, pin, into, told["because"])
            finally:
                self._prune()
        except _Moving as why:
            return self._check(told | {"watermarks": why.marks, "why": str(why), "stage": stage})
        except Exception as why:  # One that fails is said, and the next tick tries again.
            said = str(why) if isinstance(why, _Unread) else _said(why)
            c = self._check(told | {"why": said, "stage": stage})
            if last is None and stage != "predict" and not isinstance(why, _Unread):
                raise  # It never was as it should be: what was given is wrong, not the moment.
            return c
        return self._check(told | {"made": record["name"]})

    def follow(self, *, until: datetime | None = None, every: float = 60.0,
               sleep: Callable[[float], None] | None = None,
               say: Callable[[dict], None] | None = None) -> None:  # fmt: skip
        """Tick, then again after ``every`` seconds, until a time or until stopped. ``say`` is
        told each tick that did anything but find nothing new."""
        import time

        sleep = sleep or time.sleep
        until = None if until is None else instant(until)
        self._begin(instant(self.clock()))
        with self._only():
            while until is None or instant(self.clock()) < until:
                c = self.tick()
                if say is not None and c["why"] != NOTHING:
                    say(c)
                left = every if until is None else (
                    until - instant(self.clock())).total_seconds()  # fmt: skip
                sleep(max(0.0, min(every, left)))

    def _known(self, now: datetime) -> dict:
        """What there is of the player forecasts. Where they cannot be read again, those read
        last are kept, and why is said."""
        why = None
        try:
            self._projections = self.frozen() if callable(self.frozen) else self.frozen
        except (OSError, ValueError, KeyError, TypeError) as error:
            if self._projections is None:
                raise
            why = _said(error)
        held = self._projections
        return {"players": held and held.known(now), "players_why": why}

    def _because(self, last: Mapping | None, marks: Mapping, players: Mapping | None,
                 now: datetime) -> list[str]:  # fmt: skip
        """Why to predict again now; nothing where there is no reason to."""
        if last is None:
            return ["nothing was predicted yet"]
        broken = [why for name in ("tonight", "tomorrow") if (why := self.served(last, name))]
        return [*_stale(last, marks, now, self.refresh), *_due(last, players, now), *broken]

    def _read(self, told: dict) -> dict:
        """Where the service stands, read again where it cannot be read, up to ``tries`` times."""
        for n in range(self.tries):
            try:
                return recorded.stands(self.service, self.follower)
            except TRANSIENT as why:
                self._failed(told, "read", why, n)

    def _failed(self, told: dict, stage: str, why: Exception, n: int) -> None:
        """One try that failed: written down with its tick, or, the last, what the tick says."""
        if n + 1 == self.tries:
            raise _Unread(f"the service could not be {DID[stage]}, {self.tries} times: "
                          f"{_said(why)}") from why  # fmt: skip
        told["retried"].append({"stage": stage, "why": _said(why)})

    def _pin(self, now: datetime, told: dict) -> tuple[dict, Path]:
        """The ledgers copied as they stood still: the watermarks read before the copy, after it
        and of the copies the same. Its cutoff is taken once the first are read, so everything
        they count was received by then. Copied again while the service writes or cannot be
        read, up to ``tries`` times."""
        for name in self._claims():
            if not (self.folder / "pins" / name / "pinned.json").exists():
                self._drop(name)  # Left by a tick stopped while it copied.
        for n in range(self.tries):
            name, into = self._claim(now)
            try:
                before = recorded.stands(self.service, self.follower)
                pin = recorded.snapshot(self.service, self.follower, into, clock=self.clock)
                after = recorded.stands(self.service, self.follower)
            except TRANSIENT as why:
                self._drop(name)
                self._failed(told, "copy", why, n)
                continue
            except Exception:
                self._drop(name)
                raise
            if before == after == pin["watermarks"]:
                return pin, into
            self._drop(name)
            if n + 1 == self.tries:
                raise _Moving(f"the service was written {MOVING}, {self.tries} times: nothing is "
                              "predicted from what it held at no one time", after)  # fmt: skip
            told["retried"].append({"stage": "copy", "why": f"the service was written {MOVING}"})

    # Its pins.

    def _claim(self, now: datetime) -> tuple[str, Path]:
        """A new name for a pin, claimed before anything is put there, so that only what this
        watch made is ever taken away."""
        for n in count():
            name = f"{_compact(now)}-{n}"
            into, claim = self.folder / "pins" / name, self.folder / "claims" / f"{name}.json"
            if not (os.path.lexists(into) or claim.exists()):
                _once(claim, {"pin": name, "watch": self.id})
                return name, into

    def _claims(self) -> list[str]:
        """Every pin this watch claimed and has not taken away, the earliest first."""
        found = (_load(x) for x in sorted((self.folder / "claims").glob("*.json")))
        return [x["pin"] for x in found if x["watch"] == self.id]

    def _drop(self, name: str) -> None:
        """Take a pin of this watch's away: the files a pin is made of, then its folders where
        they are empty. Anything else in them is not the watch's, and stays where it is. What
        cannot be taken away now stays claimed, for a later tick."""
        into = self.folder / "pins" / name
        here = (self.folder / "pins").resolve() / name
        folders = [into / "follower" / "kept", into / "follower", into / "service", into]
        # Never through a link to elsewhere.
        folders = [f for f in folders if f.is_dir() and f.resolve().is_relative_to(here)]
        files = [into / "pinned.json", into / "service" / "archive.json"]
        files += [into / folder / (file + end) for folder, file in recorded.LEDGERS.values()
                  for end in ("", "-wal", "-shm", "-journal")]  # fmt: skip
        try:
            for path in files:
                if path.parent in folders:
                    path.unlink(missing_ok=True)
            for folder in folders:
                if not any(folder.iterdir()):
                    folder.rmdir()
            (self.folder / "claims" / f"{name}.json").unlink(missing_ok=True)
        except OSError:
            return

    def _prune(self) -> None:
        """Keep the latest pins only: each prediction keeps what it was made from."""
        for name in self._claims()[: -self.keep]:
            self._drop(name)

    # Predicting.

    def _predict(self, now: datetime, pin: Mapping, into: Path, because: list[str]) -> dict:
        """Tonight, tomorrow, the season and the players, from one pin, kept with its inputs."""
        from ..version import running

        place = self.opener(into)
        held = self._projections
        frozen = {place.key: held} if held is not None else {}
        app = Application([place], patience=None, frozen=frozen)
        zone = ZoneInfo(place.records.competition.zone)
        cutoff = instant(pin["copied"])
        s = app.select({"sport": place.sport, "competition": place.competition,
                        "cutoff": stamp(cutoff), "draws": self.draws, "seed": self.seed})  # fmt: skip
        today = cutoff.astimezone(zone).date()
        tonight, tomorrow = (edition(app, s, day=d) for d in (today, today + timedelta(days=1)))
        fixtures = place.read(cutoff).season.fixtures
        names = {x.id: sorted({x.id, *(v for _, v in x.listed)}) for x in fixtures}
        # The games whose result it holds, of those that began lately: one that ends after its
        # day turned has left tonight by then.
        settled = sorted(x.id for x in fixtures if x.status == "settled" and x.starts is not None
                         and x.starts >= cutoff - ENDED)  # fmt: skip
        for e in (tonight, tomorrow):
            self.store.keep(e, now=self.clock())
        for e in (tonight, tomorrow):
            if self.store.read(place.sport, place.competition, e["id"])["id"] != e["id"]:
                raise ValueError(f"the edition {e['id']} does not read back as made")
        there = self.clock()  # Both are there whole, and read back.
        name = _compact(now)
        record = {
            "name": name, "at": stamp(now), "zone": zone.key, "replay": self.replay,
            "sport": place.sport, "competition": place.competition,
            "inputs": {"cutoff": stamp(cutoff), "watermarks": pin["watermarks"],
                       "pin": into.name, "newest": _newest(into, cutoff),
                       "players": held and held.known(cutoff)},
            "because": because, "settled": settled,
            "answers": {
                "tonight": _day(tonight, names), "tomorrow": _day(tomorrow, names),
                "season": {"day": tonight["for"], "edition": tonight["id"],
                           "simulation": tonight["simulation"], "why": tonight["why"],
                           "teams": len(tonight["season"])},
                "players": {"tonight": _players(tonight), "tomorrow": _players(tomorrow)},
            },
            "available": stamp(there), "written": stamp(self.clock()), "code": running(),
        }  # fmt: skip
        _once(self.folder / "made" / f"{name}.json", record)
        return record

    def _check(self, told: dict) -> dict:
        """Write a tick down, whole, at the end of the log."""
        told = told | {"written": stamp(self.clock())}
        path = self.folder / "checks.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(told, sort_keys=True) + "\n").encode()
        held = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            end = os.fstat(held).st_size
            if end and os.pread(held, 1, end - 1) != b"\n":
                line = b"\n" + line  # The last line was cut off: it stays a line of its own.
            os.write(held, line)
            os.fsync(held)
        finally:
            os.close(held)
        return told


DID = {"read": "read", "copy": "copied"}


class _Unread(Exception):
    """The service could not be read or copied, however often it was tried."""


class _Moving(Exception):
    """The service wrote while it was copied, every time. Says where it stood at the last."""

    def __init__(self, why: str, marks: Mapping):
        super().__init__(why)
        self.marks = marks


def _said(why: Exception) -> str:
    return f"{type(why).__name__}: {why.args[0] if isinstance(why, KeyError) else why}"


def _newest(into: Path, cutoff: datetime) -> str | None:
    """When the newest thing a pin holds that was received by its cutoff was received. A copy
    of a service at rest, read as of a time gone by, holds later things too."""
    found = []
    for folder, file in recorded.LEDGERS.values():
        held = sqlite3.connect(f"{(into / folder / file).resolve().as_uri()}?mode=ro", uri=True)
        try:
            found.append(held.execute("SELECT max(available) FROM facts WHERE available <= ?",
                                      (stamp(cutoff),)).fetchone()[0])  # fmt: skip
        finally:
            held.close()
    found = [instant(x) for x in found if x]
    return stamp(max(found)) if found else None


def _stale(last: Mapping, marks: Mapping, now: datetime, refresh: timedelta) -> list[str]:
    """Why a prediction is no longer current, as of a time and where the service then stood."""
    why = []
    if last["inputs"]["watermarks"] != marks:
        why.append("newer input")
    if (
        now.astimezone(ZoneInfo(last["zone"])).date().isoformat()
        != last["answers"]["season"]["day"]
    ):
        why.append("the day turned")
    if any(
        instant(last["at"]) < instant(g["starts"]) <= now
        for name in ("tonight", "tomorrow")
        for g in last["answers"][name]["games"].values()
    ):
        why.append("a game began since")
    if now - instant(last["at"]) >= refresh:
        why.append("too old")
    return why


def _due(last: Mapping, players: Mapping | None, now: datetime) -> list[str]:
    """Why the player forecasts of a prediction are no longer current, as of a time and what
    there then was of them. One comes due by its game's start and the model's lead time, as the
    prediction itself says, whether or not there turns out to be one."""
    why = []
    days = (last["answers"]["players"][name]["games"] for name in ("tonight", "tomorrow"))
    if any(g["due"] and instant(g["due"]) <= now for games in days for g in games.values()):
        why.append("a player forecast came due")
    if last["inputs"]["players"] != players:
        why.append("the player forecasts changed")
    return why


def _digest(g: Mapping) -> str:
    return hashlib.sha256(json.dumps(g, sort_keys=True).encode()).hexdigest()[:16]


def _day(e: Mapping, names: Mapping) -> dict:
    """One day's edition, by game: what each is, why where it is not forecast, whether its
    players are projected, every name the records know it by, and a digest of all the
    edition says of it."""
    players = {g["id"]: g["status"] for g in (e["players"] or {}).get("games", [])}
    games = {g["id"]: {"kind": g["kind"], "status": g["status"], "starts": g["starts"],
                       "why": g.get("why"), "under_way": bool(g.get("under_way")),
                       "players": players.get(g["id"]), "names": names.get(g["id"], [g["id"]]),
                       "digest": _digest(g)}
             for g in e["games"]}  # fmt: skip
    return {"day": e["for"], "edition": e["id"], "simulation": e["simulation"], "why": e["why"],
            "accounted": e["accounted"], "games": games}  # fmt: skip


def _players(e: Mapping) -> dict:
    """One day's player forecasts, by game: projected, not yet, with when it is due, or why not;
    how far they cover the day; and the model they are from, which no season is drawn with."""
    p = e["players"]
    told = {g["id"]: g for g in p["games"]}
    unknown = p["why"] if p["status"] == UNAVAILABLE else "who plays in it is not known yet"
    games, model = {}, None
    for g in e["games"]:
        x = told.get(g["id"]) or {"status": UNCOVERED, "why": unknown, "origin": None}
        o = x["origin"] or {}
        if o and (model is None or x["status"] == PROJECTED):
            model = {k: o[k] for k in ("model", "model_id", "trained_through", "lead_seconds",
                                       "mode", "rebuilt", "source")}  # fmt: skip
        games[g["id"]] = {
            "status": x["status"], "why": x["why"],
            "due": o.get("issued") if x["status"] == NOT_YET else None,
            "issued": o.get("issued") if x["status"] == PROJECTED else None,
            "forecast": o.get("forecast_id")}  # fmt: skip
    wanted = [games[g["id"]] for g in e["games"] if g["status"] not in CALLED_OFF]
    n, done = len(wanted), sum(1 for g in wanted if g["status"] == PROJECTED)
    due = min((g["due"] for g in wanted if g["due"]), default=None)
    status, why = "available" if done == n else "partial" if done else UNAVAILABLE, None
    if not wanted:
        status, why = UNAVAILABLE, f"no game is set for {e['for']}"
    elif p["status"] == UNAVAILABLE:
        why = p["why"]
    elif done < n:
        why = f"{done or 'none'} of its {n} game{'s' * (n > 1)} projected"
        if due is not None:
            why += f", the next due at {due}"
        else:
            why += ": " + Counter(g["why"] for g in wanted if g["why"]).most_common(1)[0][0]
    return {"day": e["for"], "edition": e["id"], "status": status, "why": why, "games": games,
            "accounted": dict(sorted(Counter(g["status"] for g in games.values()).items())),
            "due": due, "model": model}  # fmt: skip


def _why(r: Mapping, name: str) -> str | None:
    """Why a prediction holds no such answer, or None where it does."""
    a = r["answers"][name]
    if name != "players":
        return a["why"]
    if any(d["status"] != UNAVAILABLE for d in a.values()):
        return None
    tonight, tomorrow = a["tonight"]["why"], a["tomorrow"]["why"]
    return tonight if tonight == tomorrow else f"tonight, {tonight}; tomorrow, {tomorrow}"


def _readings(made: list[dict], checks: list[dict]) -> list[dict]:
    """Every time the watch is known to have run, the earliest first: each tick written down,
    and each prediction kept by a tick that was stopped before it was, which read the service
    too."""
    said = {c["made"] for c in checks}
    lone = [{"at": r["at"], "written": r["written"], "watermarks": r["inputs"]["watermarks"],
             "players": r["inputs"]["players"], "players_why": None, "made": r["name"],
             "why": None, "unfinished": True} for r in made if r["name"] not in said]  # fmt: skip
    return sorted([*checks, *lone], key=lambda c: (instant(c["at"]), instant(c["written"])))


def status(made: list[dict], checks: list[dict], as_of: datetime | None = None, *,
           refresh: timedelta = REFRESH, gap: timedelta = GAP,
           served: Callable[[Mapping, str], str | None] = lambda r, name: None) -> dict:  # fmt: skip
    """Each answer of the latest prediction, as of a time, or of the last thing written; see the
    module. ``served`` says why an answer of a prediction cannot be served, where it cannot."""
    written = [instant(x["written"]) for x in (*made, *checks)]
    at = instant(as_of) if as_of is not None else max(written, default=None)
    made = [r for r in made if instant(r["written"]) <= at]
    checks = [c for c in checks if instant(c["written"]) <= at]
    readings = _readings(made, checks)
    if not readings:
        return {"as_of": at and stamp(at), "replay": None, "answers": None,
                "delivery": None, "why": "nothing was checked by then"}  # fmt: skip
    tried = readings[-1]
    seen = next((c for c in reversed(readings) if c["watermarks"] is not None), None)
    answers = {}
    if not made:
        why = tried["why"] or "nothing was predicted by then"
        answers = {name: {"status": UNAVAILABLE, "why": why} for name in ANSWERS}
    else:
        last = made[-1]
        stale = _stale(last, seen["watermarks"], at, refresh)
        if at - instant(tried["at"]) > gap:
            stale.append("not checked since")
        if tried is not seen:
            stale.append("the service could not be read since")
        late = _due(last, seen["players"], at)
        if tried["players_why"]:
            late.append("the player forecasts could not be read again since")
        newer = next((c for c in readings if instant(c["at"]) > instant(last["at"])
                      and c["watermarks"] not in (None, last["inputs"]["watermarks"])),
                     None)  # fmt: skip
        for name in ANSWERS:
            lost = served(last, name)
            why = _why(last, name) or lost
            behind = stale + late if name == "players" else stale
            answers[name] = {
                "status": UNAVAILABLE if why else "stale" if behind else "current",
                "why": why, "stale": behind, **_dated(last, name),
                "inputs": last["inputs"]["watermarks"], "checked": seen["at"],
                "finished": any(c["made"] == last["name"] for c in checks),
                "unread": None if tried is seen else {"at": tried["at"], "why": tried["why"]},
                "behind": None if newer is None else {"seen": newer["at"],
                                                      "watermarks": newer["watermarks"]},
            }  # fmt: skip
            if name in ("tonight", "tomorrow"):
                answers[name]["games"] = None if lost else {
                    id: {"kind": g["kind"], "why": g["why"], "since": _since(made, name, id)}
                    for id, g in last["answers"][name]["games"].items()}  # fmt: skip
            if why:
                good = next((r for r in reversed(made[:-1])
                             if not _why(r, name) and not served(r, name)), None)  # fmt: skip
                answers[name]["last_good"] = good and {"status": "stale", **_dated(good, name)}
    return {"as_of": stamp(at), "replay": bool(made and made[-1]["replay"]), "answers": answers,
            "delivery": delivery(made, checks, gap=gap), "why": None}  # fmt: skip


def _dated(r: Mapping, name: str) -> dict:
    """When an answer of a prediction was made and there, and what it is from: its edition and
    simulation, or, of players, each day's word on them."""
    a = r["answers"][name]
    return {"made": r["at"], "calculated": r["inputs"]["cutoff"], "available": r["available"],
            **({"days": a, "given": r["inputs"]["players"]} if name == "players" else
               {k: a[k] for k in ("day", "edition", "simulation")})}  # fmt: skip


def _since(made: list[dict], name: str, id: str) -> str:
    """When the latest prediction's word on a game was first there, unchanged since."""
    want = made[-1]["answers"][name]["games"][id]["digest"]
    since = made[-1]
    for r in reversed(made):
        g = r["answers"][name]["games"].get(id)
        if g is None or g["digest"] != want:
            break
        since = r
    return since["available"]


def delivery(made: list[dict], checks: list[dict], *, gap: timedelta = GAP) -> dict:
    """How the watch delivered; see the module."""
    took, before = [], None
    for r in made:
        marks = r["inputs"]["watermarks"]
        if before is not None and marks != before and r["inputs"]["newest"]:
            took.append((instant(r["available"]) - instant(r["inputs"]["newest"])).total_seconds())
        before = marks
    readings = _readings(made, checks)

    def span(a: Mapping, n: int | None) -> dict:
        """From one reading to another, and when the predictions were current again after it."""
        b = None if n is None else readings[n]
        back = None if n is None else next(
            (c for c in readings[n:] if c["made"] or c["why"] == NOTHING), None)  # fmt: skip
        again = None if back is None else _again(back, made)
        return {"from": a["at"], "to": b and b["at"],
                "seconds": b and (instant(b["at"]) - instant(a["at"])).total_seconds(),
                "current_again": again, "recovery": None if again is None else
                (instant(again) - instant(b["at"])).total_seconds()}  # fmt: skip

    gaps = [span(a, n + 1) for n, (a, b) in enumerate(zip(readings, readings[1:], strict=False))
            if instant(b["at"]) - instant(a["at"]) > gap]  # fmt: skip
    outages, n = [], 0
    while n < len(readings):
        until = next((m for m in range(n, len(readings)) if readings[m]["watermarks"]), None)
        if until != n:
            lost = readings[n:until]
            outages.append(span(lost[0], until) | {"checks": len(lost), "why": lost[-1]["why"]})
        if until is None:
            break
        n = until + 1
    failed = [
        c["why"] for c in checks if c["why"] and c["why"] != NOTHING and MOVING not in c["why"]
    ]
    return {
        "checks": len(checks), "predictions": len(made),
        "unfinished": len(readings) - len(checks),
        "unpinned": sum(1 for c in checks if c["why"] and MOVING in c["why"]),
        "failed": len(failed), "failures": dict(Counter(failed)),
        "retried": sum(len(c["retried"]) for c in checks),
        "latency": None if not took else {"took_in": len(took), "median": median(took),
                                          "most": max(took)},
        "gaps": gaps, "outages": outages,
    }  # fmt: skip


def _again(check: Mapping, made: list[dict]) -> str | None:
    """When the predictions were current after a check: when the one it made was there, or the
    check itself where nothing had come in."""
    if check["made"]:
        return next((r["available"] for r in made if r["name"] == check["made"]), None)
    return check["written"]


def coverage(made: list[dict], *, replay: bool | None = None) -> dict:
    """Every distinct game the watch named, tonight or tomorrow: one game however many names it
    went by, as a game known first by its schedule's name and then by its listing's is. For
    each, from the latest word on it: its start and state; whether a prediction naming it was
    there before it started; whether one forecast it; what the last one before the start
    said; and whether its players were projected before then, and why not. A game called off, or named once
    and since on neither day watched, is counted apart. The totals reconcile: each game named
    is called off, left, or watched, and each watched game was forecast, conditional,
    unsupported or not there by the last prediction before its start."""
    one: dict[str, str] = {}

    def find(x: str) -> str:
        while one.setdefault(x, x) != x:
            x = one[x]
        return x

    for r in made:
        for name in ("tonight", "tomorrow"):
            for id, g in r["answers"][name]["games"].items():
                for other in g.get("names", [id]):
                    a, b = find(id), find(other)
                    if a != b:
                        one[max(a, b)] = min(a, b)
    named: dict[str, list] = {}
    days: dict[str, list] = {}
    for r in made:
        for name in ("tonight", "tomorrow"):
            a = r["answers"][name]
            days.setdefault(a["day"], []).append((r, {find(id) for id in a["games"]}))
            for id, g in a["games"].items():
                named.setdefault(find(id), []).append((r, a["day"], id, g))
    rows, total = [], Counter()
    for key, seen in sorted(named.items(), key=lambda x: (x[1][-1][3]["starts"], x[1][-1][2])):
        r, day, id, g = seen[-1]
        starts = instant(g["starts"])
        left = next((x["at"] for x, ids in days[day] if instant(x["at"]) > instant(r["at"])
                     and key not in ids), None)  # fmt: skip
        before = [(x, h) for x, _, _, h in seen if instant(x["available"]) < starts]
        last = before[-1][1] if before else None
        told = before[-1][0]["answers"]["players"] if before else {}
        told = next((d["games"][i] for d in told.values() for i in {id, *g["names"]}
                     if i in d["games"]), None)  # fmt: skip
        row = {
            "game": id, "names": sorted({i for _, _, i, _ in seen}), "starts": g["starts"],
            "status": g["status"], "day": day, "days": sorted({d for _, d, _, _ in seen}),
            "left": left, "there": before[0][0]["available"] if before else None,
            "forecast": next((x["available"] for x, h in before if h["kind"] == "forecast"),
                             None),
            "last": None if last is None else {"kind": last["kind"], "why": last["why"]},
            "players": next((x["available"] for x, h in before if h["players"] == PROJECTED),
                            None),
            "players_last": told and {"status": told["status"], "why": told["why"]},
            "settled": next((x["available"] for x in made
                             if instant(x["available"]) >= starts
                             and ({i for _, _, i, _ in seen} | set(g["names"]))
                             & set(x.get("settled", ()))), None),
        }  # fmt: skip
        rows.append(row)
        if g["status"] in CALLED_OFF:
            total["called off"] += 1
        elif left:
            total["named and since on neither day"] += 1
        else:
            total["watched"] += 1
            total[f"last before the start: {last['kind'] if last else 'not there'}"] += 1
            total["there before the start"] += bool(before)
            total["forecast before the start"] += bool(row["forecast"])
            total["players projected before the start"] += bool(row["players"])
            # Its result since read, which a forecast could be checked against. None is.
            total["forecast before the start, its result read since"] += bool(
                row["forecast"] and row["settled"]
            )
    total = {"games": len(rows), **dict(sorted(total.items())), "predictions": len(made)}
    replay = bool(made and made[-1]["replay"]) if replay is None else replay
    return {"games": rows, "total": total, "delivery": "replayed" if replay else "by receipt"}


__all__ = ["ANSWERS", "DRAWS", "ENDED", "GAP", "KEEP", "REFRESH", "SEED", "TRIES", "Watch", "Watched",
           "coverage", "delivery", "status"]  # fmt: skip
