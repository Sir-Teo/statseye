"""Predictions kept current from a running service, read only, in a folder of their own.

    from statseye.engine.season import recorded
    from statseye.engine.season.current import Watch

    watch = Watch(".archives/live-nba", ".archives/follow-nba", "work/current",
                  opener=lambda into: recorded.nba(into), forecast="doubted")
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
the same inputs read again give the same editions, and with the schedule of
its two days and the teams' names as the records then had them. The editions
are kept in ``editions/`` and read back, at a time the prediction gives as
``ready``. Then it is kept itself, in ``made/``.

Every tick is written down in ``checks.jsonl``, with where the service stood,
what was made, or why nothing was. That line is written once the prediction
is whole on the disk, and is its receipt: it has the digest of what was kept.
Until the line is there the prediction is not, for any reader; once it is, any
reader can open it. One changed since is not what was published, and is not
read.

When that was is a matter of its own. A line cannot say when it was there, as
its own time, ``written``, is taken before it is. So once it is on the disk a
second line says so, with a time taken after. A prediction is ``available``
from that time: by then it was surely there. ``proof`` is how that is known:

- ``confirmed``: by that second line;
- ``next check``: there is none, as in a folder of an older format or where
  the tick was stopped. The next tick read the line, so it was there when that
  tick began;
- None: neither is there yet. It was there when it was read, and no earlier
  time is claimed for it.

``earliest`` is the first it may have been there. Where a game began between
the two, the prediction is never said to have been there before its start.

A tick stopped before its line leaves a prediction with no receipt. The next
tick finds it, checks it against its editions and writes its receipt: it is
published from then, and ``uncertain`` says since when it may have been there.

``status`` is read as of a time, from what was there by then: now, where
none is given, or the end of a replay. It can also be read as of one
prediction, by its name, which stays the same one whatever is published after. For each answer it says:

- when it was calculated and from what;
- when it was there;
- whether it is still current, or why not: newer input not yet taken in, the
  day turned, a game began, too old, no check since, or the service not read
  since;
- why it is unavailable, where it is: no season, no player projected, or a
  prediction or an edition that no longer reads back as it was published;
- for each game, since when its prediction has been what it is.

Players are told by day: how many of its games are projected, why the others
are not, and when the next is due.

An answer that is unavailable is shown beside the last one that was not,
which is never said to be current. ``delivery`` counts the ticks and
predictions, the pins refused, the failures and the times the service could
not be read. For every prediction that took in something new, it gives how
long it took from the newest thing received to the prediction being there. It
lists the spans with no check and those with no reading, and how long after
each the predictions were current again. ``coverage`` counts, for every
distinct game watched, what was there before it started, in all and for each
day by itself.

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
import re
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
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
FORMAT, READS = 4, (2, 3, 4)
"""How a folder is kept, and what can still be read. Format 3 has no second line that says when a
receipt was there. A prediction of format 2 has no digest in its receipt either, and no schedule of
its own."""
CONFIRMED, NEXT = "confirmed", "next check"
"""How it is known by when a receipt was there."""
NAME = re.compile(r"\d{8}T\d{12}Z")
"""A prediction's name. No time is written so, and it is the same prediction for good."""
PARTS = ("answers", "at", "because", "code", "competition", "inputs", "replay", "settled", "sport",
         "written", "zone")  # fmt: skip
"""What every prediction has, of either format."""
UNREAD = "not read"
"""The word on a game of a prediction that cannot be shown to be as it was published."""
CALLED_OFF = ("postponed", "canceled", "cancelled")
TRANSIENT = (sqlite3.OperationalError, recorded.Unsettled, OSError)
"""What may be over by the next try: a ledger held, or between two states, or a disk not there."""
NOTHING = "nothing came in since the last prediction"
LOST = "the last prediction does not read back as it was published"
MOVING = "while it was copied"


@dataclass(frozen=True)
class Stand:
    """What was there as of a time, or as of one prediction, read once, so that all that is said
    of it is of the same."""

    at: datetime
    made: list[dict]
    lost: list[dict]
    checks: list[dict]


def forecast(folder: str | Path) -> str | None:
    """The name of the forecast a watch's folder was begun with, by ``places.option``. A folder
    begun before December 24, 2026 names none, and has the ratings taken to be exact."""
    return Watched(folder)._kept().get("forecast")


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
        if found.get("format") not in READS:
            raise ValueError(f"{self.folder} was watched in another format, "
                             f"{found.get('format')}: this reads {READS[0]} to "
                             f"{READS[-1]}")  # fmt: skip
        return found

    @staticmethod
    def _receipts(checks: list[dict]) -> dict[str, dict]:
        """The receipt of each prediction some ticks published: the line of the tick that kept
        it, or, where that one was stopped before its line, of the next, which found it."""
        found: dict[str, dict] = {}
        for c in checks:
            digests = c.get("records") or {}
            for name in filter(None, (c["made"], *digests)):
                found.setdefault(name, {"at": c["there"], "since": c["written"],
                                        "proof": c["proof"], "found": name != c["made"],
                                        "digest": digests.get(name)})  # fmt: skip
        return dict(sorted(found.items()))

    def _one(self, name: str, receipt: Mapping | None) -> dict:
        """One prediction as it was kept, with what its receipt says of it: when it was there,
        since when it may have been, and whether what is kept is proved to be what was
        published. Refused where it is not."""
        path = self.folder / "made" / f"{name}.json"
        try:
            raw = path.read_bytes()
        except OSError as why:
            raise ValueError(f"{path} cannot be read: {_said(why)}") from None
        want = receipt and receipt["digest"]
        if want and hashlib.sha256(raw).hexdigest() != want:
            raise ValueError(f"{path} was changed since it was published")
        try:
            r = json.loads(raw)
            if r["name"] != name:
                raise ValueError("it is of another name")
            if gone := sorted({*PARTS} - {*r}) + sorted({*ANSWERS} - {*r["answers"]}):
                raise ValueError(f"it has no {', '.join(gone)}")
            ready = r["ready"] if "ready" in r else r["available"]
            since = r["written"] if receipt is None or receipt["found"] else receipt["since"]
        except (ValueError, KeyError, TypeError) as why:
            raise ValueError(f"{path} is not a prediction as it was kept: {_said(why)}") from None
        there, proof = receipt and receipt["at"], receipt and receipt["proof"]
        sure = receipt is None or (proof == CONFIRMED and not receipt["found"]) or since == there
        return {**r, "ready": ready, "available": there, "proof": proof, "earliest": since,
                "uncertain": None if sure else since, "proved": bool(want)}  # fmt: skip

    def made(self, until: datetime | None = None) -> list[dict]:
        """Every prediction published by a time that reads back as it was, the earliest first."""
        return self._all(until)[0]

    def lost(self, until: datetime | None = None) -> list[dict]:
        """Every prediction published by a time that no longer reads back as it was, and why."""
        return self._all(until)[1]

    def _all(self, until: datetime | None = None) -> tuple[list[dict], list[dict]]:
        return self._opened(self.checks(until))

    def _opened(self, checks: list[dict]) -> tuple[list[dict], list[dict]]:
        made, lost = [], []
        for name, receipt in self._receipts(checks).items():
            try:
                made.append(self._one(name, receipt))
            except ValueError as why:
                lost.append({"name": name, "available": receipt["at"], "why": str(why)})
        return made, lost

    def stand(self, as_of: "datetime | str | Stand | None" = None) -> Stand:
        """What was there as of a time, or now where none is given; or as of one prediction, by
        its name: that one and those before it, when it was there. A name no prediction has, or
        one that cannot be opened, is refused, and never read as another."""
        if isinstance(as_of, Stand):
            return as_of
        if not (isinstance(as_of, str) and NAME.fullmatch(as_of)):
            checks, read = self._log()
            at = read if as_of is None else instant(as_of)
            checks = [c for c in checks if instant(c["there"]) <= at]
            return Stand(at, *self._opened(checks), checks)
        checks, _ = self._log()
        made, lost = self._opened(checks)
        if why := next((x["why"] for x in lost if x["name"] == as_of), None):
            raise ValueError(f"the prediction {as_of} no longer reads back as it was published: "
                             f"{why}")  # fmt: skip
        if (r := next((r for r in made if r["name"] == as_of), None)) is None:
            kept = (self.folder / "made" / f"{as_of}.json").exists()
            raise ValueError(f"the prediction {as_of} " + (
                "was kept with nothing to prove it was published" if kept else
                "is not here"))  # fmt: skip
        at = instant(r["available"])
        return Stand(at, [x for x in made if x["name"] <= as_of],
                     [x for x in lost if x["name"] < as_of],
                     [c for c in checks if instant(c["there"]) <= at])  # fmt: skip

    def _latest(self) -> tuple[dict | None, str | None]:
        """The latest prediction that reads back, reading none before it, and why the one
        published last does not, where it is not that one."""
        lost = None
        for name, receipt in reversed(self._receipts(self.checks()).items()):
            try:
                return self._one(name, receipt), lost
            except ValueError as why:
                lost = lost or str(why)
        return None, lost

    def unconfirmed(self) -> list[dict]:
        """Each prediction kept with no receipt, as things are now: one being published, or one a
        tick was stopped on. It is not published until a tick says so."""
        known, found = self._receipts(self.checks()), []
        for path in sorted((self.folder / "made").glob("*.json")):
            if path.stem not in known:
                try:
                    found.append(self._one(path.stem, None))
                except ValueError:
                    continue  # Nothing can be said of it, and nothing is.
        return found

    def checks(self, until: datetime | None = None) -> list[dict]:
        """Every tick whose line was there by a time, the earliest first, each with ``there``, when
        it surely was, and ``proof``, how that is known: see the module. A line not written whole,
        as a tick was stopped while writing it, is not one."""
        found, _ = self._log()
        return [c for c in found if until is None or instant(c["there"]) <= instant(until)]

    def _log(self) -> tuple[list[dict], datetime]:
        """Every tick written down, and the time they were read: now, by the watch's clock; or,
        of a replay read by no clock of its own, when the last of it was."""
        path = self.folder / "checks.jsonl"
        raw = path.read_bytes() if path.exists() else b""
        found, by = [], {}
        for line in raw.split(b"\n"):
            try:
                c = json.loads(line)
            except ValueError:
                continue
            if not isinstance(c, dict):
                continue
            if "confirms" in c:
                held = by.get(c["confirms"])
                if held is not None and held["there"] is None:
                    held |= {"there": max(held["written"], c["there"], key=instant),
                             "proof": CONFIRMED}  # fmt: skip
                continue
            # The tick before it was over when this one began, which read its line.
            if found and found[-1]["there"] is None:
                found[-1] |= {"there": max(found[-1]["written"], c["at"], key=instant),
                              "proof": NEXT}  # fmt: skip
            found.append({**c, "there": None, "proof": None})
            by[hashlib.sha256(line).hexdigest()] = found[-1]
        if self.clocked or not raw or not self._kept()["replay"]:
            read = instant(self.clock())  # Taken after it was read.
        else:
            read = max((instant(c["there"] or c["written"]) for c in found),
                       default=instant(self.clock()))  # fmt: skip
        if found and found[-1]["there"] is None:
            found[-1]["there"] = max(found[-1]["written"], stamp(read), key=instant)
        return found, read

    def _at(self, as_of: datetime | str | None) -> datetime:
        """The one time everything is read as of: the one given, or that of a prediction named,
        or when it is read."""
        if as_of is None:
            return self._log()[1]
        if isinstance(as_of, str) and NAME.fullmatch(as_of):
            return self.stand(as_of).at
        return instant(as_of)

    def served(self, r: Mapping, name: str) -> str | None:
        """Why one answer of a prediction cannot be served as it was made, or None: each edition
        it is from must be there, read back whole, and be the one the prediction names, of its
        cutoff, day, simulation and games. Where no receipt proves that the prediction is as it
        was published, all it says of the answer must be what its editions say too."""
        try:
            return self._served(r, name)
        except (KeyError, TypeError, AttributeError, ValueError) as why:
            return f"this prediction does not say what one says of {name}: {_said(why)}"

    def _served(self, r: Mapping, name: str) -> str | None:
        today = instant(r["inputs"]["cutoff"]).astimezone(ZoneInfo(r["zone"])).date()
        for day in {"season": ("tonight",), "players": ("tonight", "tomorrow")}.get(name, (name,)):
            a = r["answers"][day]
            try:
                e = self.store.read(r["sport"], r["competition"], a["edition"])
            except (KeyError, ValueError, OSError) as why:
                return f"its edition {a['edition']} does not read back: {_said(why)}"
            on = today + timedelta(days=day == "tomorrow")
            if (e["as_of"], e["for"], e["simulation"]) != (
                    r["inputs"]["cutoff"], a["day"], a["simulation"]) or (
                    e["for"] != on.isoformat()) or {
                    g["id"]: _digest(g) for g in e["games"]} != {
                    id: g["digest"] for id, g in a["games"].items()}:  # fmt: skip
                return f"its edition {a['edition']} is not the one this prediction was made with"
            if r.get("proved"):
                continue  # What it says is what was published, whatever this program would say.
            says = {day: (a, _day(e, {id: g["names"] for id, g in a["games"].items()}))}
            if name == "season":
                says[name] = r["answers"][name], _whole(e)
            if name == "players":
                says[name] = r["answers"][name][day], _players(e)
            for part, (said, own) in says.items():
                if wrong := sorted(k for k in {*said, *own} if said.get(k) != own.get(k)):
                    return (f"what this prediction says of {part} is not what its edition "
                            f"{e['id']} says: {', '.join(wrong)}")  # fmt: skip
        return None

    def sound(self, as_of: datetime | str | Stand | None = None) -> list[dict]:
        """Every prediction published by a time, with no word on any game, season or player that
        is not proved to be what was published: not by its receipt, and not by its editions."""
        found = []
        for r in self.stand(as_of).made:
            if not r["proved"]:
                answers = dict(r["answers"])
                for name in ANSWERS:
                    if why := self.served(r, name):
                        answers[name] = _unread(answers[name], name, why)
                r = {**r, "answers": answers}
            found.append(r)
        return found

    def status(self, as_of: datetime | str | Stand | None = None) -> dict:
        """Each answer as of a time, or of one prediction by its name, from what was there by
        then, by the terms the folder was watched on: see the module."""
        kept, held = self._kept(), self.stand(as_of)
        return status(held.made, held.checks, held.at, lost=held.lost,
                      refresh=timedelta(seconds=kept["refresh"]),
                      gap=timedelta(seconds=kept["gap"]), served=self.served)  # fmt: skip

    def coverage(self, as_of: datetime | str | Stand | None = None) -> dict:
        """Every distinct game watched, from what was there by a time: see ``coverage``."""
        held = self.stand(as_of)
        return {"as_of": stamp(held.at),
                **coverage(self.sound(held), replay=self._kept()["replay"])}  # fmt: skip


class Watch(Watched):
    """Predictions kept current from one service, read only, in a folder of their own.

    ``opener`` makes a place of a pin, as ``recorded.nba`` does; ``frozen``
    is the frozen player forecasts, where there are any, or a function that
    gives them, called at each tick, as ``frozen.reread`` makes. A watch
    given a clock is a replay unless ``replay`` says otherwise. The terms,
    with ``refresh`` and ``gap``, are fixed when the watch first ticks in its
    folder: a later tick on other terms is refused, and every reader of the
    folder reads by them. ``forecast`` is the name of the one the places of
    ``opener`` have, as ``places.option`` gives it, and is one of the terms.
    Where they have the other, a tick says so and predicts nothing.
    """

    def __init__(self, service: str | Path, follower: str | Path, folder: str | Path, *,
                 opener: Callable[[Path], object],
                 frozen: Frozen | Callable[[], Frozen] | None = None, draws: int = DRAWS,
                 seed: int = SEED, clock: Callable[[], datetime] | None = None,
                 replay: bool | None = None, tries: int = TRIES, keep: int = KEEP,
                 refresh: timedelta = REFRESH, gap: timedelta = GAP,
                 forecast: str | None = None):  # fmt: skip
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
        self.forecast = forecast
        self._projections: Frozen | None = None
        self._alone = False

    # Terms.

    def _terms(self) -> dict:
        # Left out where there is none, as in every folder begun before there was such a term.
        named = {} if self.forecast is None else {"forecast": self.forecast}
        return named | {"service": str(self.service.resolve()), "follower": str(self.follower.resolve()),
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
        if {k: found.get(k) for k in ("forecast", *terms)} != {"forecast": None} | terms:
            raise ValueError(f"{self.folder} watches on other terms, begun {found['started']}: "
                             "give its service, follower, draws, seed, clock, refresh, gap and "
                             "forecast")  # fmt: skip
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
        self._begin(instant(self.clock()))
        with self._only():
            # Taken once no other watch is at work here: whatever is in the log was there by now.
            return self._tick(instant(self.clock()))

    def _tick(self, now: datetime) -> dict:
        # What a tick stopped before its line had kept is published by this one's.
        found = [r for r in self.unconfirmed() if not any(self.served(r, n) for n in ANSWERS)]
        told = {"at": stamp(now), "watermarks": None, "players": None, "players_why": None,
                "because": [], "made": None, "why": None, "stage": None, "retried": [],
                "records": {r["name"]: self._sum(r["name"]) for r in found}}  # fmt: skip
        last, lost = self._latest()
        if found and (last is None or found[-1]["name"] > last["name"]):
            last, lost = found[-1], None
        told |= self._known(now)
        stage = "read"
        try:
            told["watermarks"] = marks = self._read(told)
            told["because"] = [LOST] if lost else self._because(
                last, marks, told["players"], now)  # fmt: skip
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
            if last is None and not lost and stage != "predict" and not isinstance(why, _Unread):
                raise  # It never was as it should be: what was given is wrong, not the moment.
            return c
        name = record["name"]
        return self._check(told | {"made": name, "records": {**told["records"],
                                                             name: self._sum(name)}})  # fmt: skip

    def _sum(self, name: str) -> str:
        """The digest of a prediction as it is on the disk."""
        path = self.folder / "made" / f"{name}.json"
        _settled(path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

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
        broken = dict.fromkeys(why for name in ANSWERS if (why := self.served(last, name)))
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
        from .places import learned, option, unsure

        place = self.opener(into)
        if place.provider in (learned, unsure) and option(place) != self.forecast:
            how = "leaves out" if option(place) is None else "keeps"
            raise ValueError(f"the opener {how} the doubt about each team, and {self.folder} was "
                             "begun the other way. Open it with the forecast current.forecast "
                             "gives, or begin another folder")  # fmt: skip
        held = self._projections
        frozen = {place.key: held} if held is not None else {}
        app = Application([place], patience=None, frozen=frozen)
        zone = ZoneInfo(place.records.competition.zone)
        cutoff = instant(pin["copied"])
        s = app.select({"sport": place.sport, "competition": place.competition,
                        "cutoff": stamp(cutoff), "draws": self.draws, "seed": self.seed})  # fmt: skip
        today = cutoff.astimezone(zone).date()
        tonight, tomorrow = (edition(app, s, day=d) for d in (today, today + timedelta(days=1)))
        season = place.read(cutoff).season
        fixtures, names = season.fixtures, {x.id: _names(x) for x in season.fixtures}
        # The games whose result it holds, of those that began lately: one that ends after its
        # day turned has left tonight by then.
        settled = sorted(x.id for x in fixtures if x.status == "settled" and x.starts is not None
                         and x.starts >= cutoff - ENDED)  # fmt: skip
        for e in (tonight, tomorrow):
            _settled(self.store.keep(e, now=self.clock()))
        for e in (tonight, tomorrow):
            if self.store.read(place.sport, place.competition, e["id"])["id"] != e["id"]:
                raise ValueError(f"the edition {e['id']} does not read back as made")
        ready = self.clock()  # Both are there whole, and read back.
        name = _compact(now)
        record = {
            "name": name, "at": stamp(now), "zone": zone.key, "replay": self.replay,
            "sport": place.sport, "competition": place.competition,
            "inputs": {"cutoff": stamp(cutoff), "watermarks": pin["watermarks"],
                       "pin": into.name, "newest": _newest(into, cutoff),
                       "players": held and held.known(cutoff)},
            "because": because, "settled": settled,
            "manifest": manifest(season, zone, (tonight["for"], tomorrow["for"])),
            "answers": {
                "tonight": _day(tonight, names), "tomorrow": _day(tomorrow, names),
                "season": _whole(tonight),
                "players": {"tonight": _players(tonight), "tomorrow": _players(tomorrow)},
            },
            "ready": stamp(ready), "written": stamp(self.clock()), "code": running(),
        }  # fmt: skip
        _once(self.folder / "made" / f"{name}.json", record)
        return record

    def _check(self, told: dict) -> dict:
        """Write a tick down, whole, at the end of the log; and once it is on the disk, that it is,
        with a time taken after. A reader needs the first line alone. The second only says when."""
        told = told | {"written": stamp(self.clock())}
        line = self._write(told)
        there = stamp(max(instant(told["written"]), instant(self.clock())))
        self._write({"confirms": line, "there": there})
        return told | {"there": there, "proof": CONFIRMED}

    def _write(self, record: Mapping) -> str:
        """One line at the end of the log, on the disk once this returns, and its digest."""
        path = self.folder / "checks.jsonl"
        new = not path.exists()
        raw = json.dumps(record, sort_keys=True).encode()
        left = raw + b"\n"
        held = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            end = os.fstat(held).st_size
            if end and os.pread(held, 1, end - 1) != b"\n":
                left = b"\n" + left  # The last line was cut off: it stays a line of its own.
            while left:
                left = left[os.write(held, left):]  # fmt: skip
            os.fsync(held)
        finally:
            os.close(held)
        if new:
            _settled(path)
        return hashlib.sha256(raw).hexdigest()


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


def _settled(path: Path) -> None:
    """Have a file and its name on the disk, so that what is written after it is there after it."""
    for x in (path, path.parent):
        held = os.open(x, os.O_RDONLY)
        try:
            os.fsync(held)
        finally:
            os.close(held)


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


def _names(f) -> list[str]:
    """Every name the records know a game by."""
    return sorted({f.id, *(v for _, v in f.listed)})


def manifest(season, zone: ZoneInfo, days) -> dict:
    """The games a season lists on each of some days, by the competition's clock, with every name
    they are known by, and the teams' names: what a count of those days is held against, after
    the records it was read from are gone."""
    on: dict[str, list] = {day: [] for day in days}
    for f in season.fixtures:
        day = f.starts and f.starts.astimezone(zone).date().isoformat()
        if day in on:
            on[day].append({"id": f.id, "names": _names(f), "home": f.home, "away": f.away,
                            "starts": stamp(f.starts), "status": f.status})  # fmt: skip
    return {"days": {day: sorted(x, key=lambda g: (g["starts"], g["id"])) for day, x in on.items()},
            "teams": {t.id: t.name for t in season.competition.teams}}  # fmt: skip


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


def _whole(e: Mapping) -> dict:
    """The season, as the edition of its day has it."""
    return {"day": e["for"], "edition": e["id"], "simulation": e["simulation"], "why": e["why"],
            "teams": len(e["season"])}  # fmt: skip


def _unread(a: Mapping, name: str, why: str) -> dict:
    """An answer nothing proves, with nothing left in it but which games it names, and why."""
    if name == "season":
        return {**a, "simulation": None, "why": why}
    if name != "players":
        return {**a, "simulation": None, "why": why, "games": {
            id: {**g, "kind": UNREAD, "why": why, "under_way": False, "players": None}
            for id, g in a["games"].items()}}  # fmt: skip
    none = {"status": UNREAD, "why": why, "due": None, "issued": None, "forecast": None}
    return {day: {**d, "status": UNAVAILABLE, "why": why, "due": None, "model": None,
                  "games": {id: none for id in d["games"]}} for day, d in a.items()}  # fmt: skip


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


def _there(check: Mapping) -> datetime:
    """When a tick's line was surely there, or, of one told by itself, when it was written."""
    return instant(check.get("there") or check["written"])


def _readings(made: list[dict], checks: list[dict]) -> list[dict]:
    """Every time the watch is known to have run, the earliest first: each tick written down,
    and each prediction kept by a tick that was stopped before it was, which read the service
    too, once a later tick has said it is there."""
    said = {c["made"] for c in checks}
    lone = [{"at": r["at"], "written": r["written"], "watermarks": r["inputs"]["watermarks"],
             "players": r["inputs"]["players"], "players_why": None, "made": r["name"],
             "why": None, "unfinished": True} for r in made if r["name"] not in said]  # fmt: skip
    return sorted([*checks, *lone], key=lambda c: (instant(c["at"]), instant(c["written"])))


def status(made: list[dict], checks: list[dict], as_of: datetime | None = None, *,
           refresh: timedelta = REFRESH, gap: timedelta = GAP, lost: list[dict] = (),
           served: Callable[[Mapping, str], str | None] = lambda r, name: None) -> dict:  # fmt: skip
    """Each answer of the latest prediction, as of a time, or of the last thing written; see the
    module. ``lost`` are the predictions that no longer read back as they were published, and
    ``served`` says why an answer of one that does cannot be served, where it cannot."""
    written = [*(instant(r["available"]) for r in made), *map(_there, checks)]
    at = instant(as_of) if as_of is not None else max(written, default=None)
    made = [r for r in made if instant(r["available"]) <= at]
    lost = [x for x in lost if instant(x["available"]) <= at]
    checks = [c for c in checks if _there(c) <= at]
    readings = _readings(made, checks)
    if not readings:
        return {"as_of": at and stamp(at), "replay": None, "answers": None,
                "delivery": None, "why": "nothing was checked by then"}  # fmt: skip
    tried = readings[-1]
    seen = next((c for c in reversed(readings) if c["watermarks"] is not None), None)
    answers = {}

    def good(name: str, before: list[dict]) -> dict | None:
        """The last of some predictions with such an answer, dated as what it is."""
        r = next((r for r in reversed(before) if not _why(r, name) and not served(r, name)), None)
        return r and {"status": "stale", **_dated(r, name)}

    if lost and (not made or lost[-1]["name"] > made[-1]["name"]):
        # None of what it said is known any more, and no other was published in its place.
        for name in ANSWERS:
            answers[name] = {"status": UNAVAILABLE, "why": f"{LOST}: {lost[-1]['why']}",
                             "stale": [], **_dated(None, name),
                             "available": lost[-1]["available"], "last_good": good(name, made)}  # fmt: skip
    elif not made:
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
            broken = served(last, name)
            why = _why(last, name) if last.get("proved", True) else None
            why = why or broken or _why(last, name)
            behind = stale + late if name == "players" else stale
            answers[name] = {
                "status": UNAVAILABLE if why else "stale" if behind else "current",
                "why": why, "stale": behind, **_dated(last, name, broken),
                "inputs": last["inputs"]["watermarks"], "checked": seen["at"],
                "finished": any(c["made"] == last["name"] for c in checks),
                "unread": None if tried is seen else {"at": tried["at"], "why": tried["why"]},
                "behind": None if newer is None else {"seen": newer["at"],
                                                      "watermarks": newer["watermarks"]},
            }  # fmt: skip
            if name in ("tonight", "tomorrow"):
                answers[name]["games"] = None if broken else {
                    id: {"kind": g["kind"], "why": g["why"], "since": _since(made, name, id)}
                    for id, g in last["answers"][name]["games"].items()}  # fmt: skip
            if why:
                answers[name]["last_good"] = good(name, made[:-1])
    return {"as_of": stamp(at), "replay": bool(made and made[-1]["replay"]), "answers": answers,
            "delivery": delivery(made, checks, gap=gap) | {"lost": lost}, "why": None}  # fmt: skip


def _dated(r: Mapping | None, name: str, broken: str | None = None) -> dict:
    """When an answer of a prediction was made and there, and what it is from: its edition and
    simulation, or, of players, each day's word on them. Where it is broken, and no receipt
    proves what the prediction says of it, that is left out."""
    own = ("days", "given") if name == "players" else ("day", "edition", "simulation")
    none = dict.fromkeys(("made", "calculated", "available", "proof", "uncertain", *own))
    if r is None:
        return none
    none |= {"made": r["at"], "calculated": r["inputs"]["cutoff"], "available": r["available"],
             "proof": r.get("proof"), "uncertain": r.get("uncertain")}  # fmt: skip
    if broken and not r.get("proved", True):
        return none
    a = r["answers"][name]
    return none | ({"days": a, "given": r["inputs"]["players"]} if name == "players" else
                   {k: a[k] for k in own})  # fmt: skip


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
    return stamp(_there(check))


def coverage(made: list[dict], *, replay: bool | None = None) -> dict:
    """Every distinct game the watch named, tonight or tomorrow: one game however many names it
    went by, as a game known first by its schedule's name and then by its listing's is. For
    each, from the latest word on it: its start and state; whether a prediction naming it was
    there before it started; whether one forecast it; what the last one before the start
    said; and whether its players were projected before then, and why not. A forecast there only
    once its game was under way is counted as that, and so is one that may have been there
    before the start, where nothing proves it was. A game called off, or named once
    and since on neither day watched, is counted apart. The totals reconcile: each game named
    is called off, left, or watched, and each watched game was forecast, conditional,
    unsupported or not there by the last prediction before its start. ``days`` counts the games
    of each day by themselves, each game on the day it was last named on."""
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
    rows = []
    for key, seen in named.items():
        # The last word on it, of those that are known to be as they were published.
        r, day, id, g = next((x for x in reversed(seen) if x[3]["kind"] != UNREAD), seen[-1])
        starts = instant(g["starts"])
        left = next((x["at"] for x, ids in days[day] if instant(x["at"]) > instant(r["at"])
                     and key not in ids), None)  # fmt: skip
        before = [(x, h) for x, _, _, h in seen if instant(x["available"]) < starts]
        last = before[-1][1] if before else None
        told = before[-1][0]["answers"]["players"] if before else {}
        told = next((d["games"][i] for d in told.values() for i in {id, *g["names"]}
                     if i in d["games"]), None)  # fmt: skip
        after = [(x, h) for x, _, _, h in seen
                 if instant(x["available"]) >= starts and h["kind"] == "forecast"]  # fmt: skip
        row = {
            "game": id, "names": sorted({i for _, _, i, _ in seen}), "starts": g["starts"],
            "status": g["status"], "day": day, "days": sorted({d for _, d, _, _ in seen}),
            "left": left, "there": before[0][0]["available"] if before else None,
            "forecast": next((x["available"] for x, h in before if h["kind"] == "forecast"),
                             None),
            "perhaps": next((x["earliest"] for x, _ in after if x.get("earliest")
                             and instant(x["earliest"]) < starts), None),
            "under_way": next((x["available"] for x, h in after if h.get("under_way")), None),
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
    rows.sort(key=lambda g: (g["starts"], g["game"]))
    on = sorted({g["day"] for g in rows})
    replay = bool(made and made[-1]["replay"]) if replay is None else replay
    return {"games": rows, "total": _counted(rows) | {"predictions": len(made)},
            "days": {day: _counted([g for g in rows if g["day"] == day]) for day in on},
            "delivery": "replayed" if replay else "by receipt"}  # fmt: skip


def _counted(rows: list[dict]) -> dict:
    """Some of the games watched, counted by what was there before each started."""
    total = Counter()
    for g in rows:
        if g["status"] in CALLED_OFF:
            total["called off"] += 1
        elif g["left"]:
            total["named and since on neither day"] += 1
        else:
            last = g["last"]["kind"] if g["last"] else "not there"
            total["watched"] += 1
            total[f"last before the start: {last}"] += 1
            total["there before the start"] += bool(g["there"])
            total["forecast before the start"] += bool(g["forecast"])
            total["forecast only once under way"] += bool(g["under_way"] and not g["forecast"])
            total["perhaps forecast before the start"] += bool(g["perhaps"] and not g["forecast"])
            total["players projected before the start"] += bool(g["players"])
            # Its result since read, which a forecast could be checked against. None is.
            total["forecast before the start, its result read since"] += bool(
                g["forecast"] and g["settled"]
            )
    return {"games": len(rows), **dict(sorted(total.items()))}


__all__ = ["ANSWERS", "CONFIRMED", "DRAWS", "ENDED", "GAP", "KEEP", "NAME", "NEXT", "REFRESH",
           "SEED", "TRIES", "UNREAD", "Stand", "Watch", "Watched", "coverage", "delivery",
           "manifest", "status"]  # fmt: skip
