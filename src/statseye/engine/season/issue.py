"""Editions issued on a fixed schedule, each kept as it was issued, and every issue accounted for.

    from statseye.engine.season.issue import Issuer

    issuer = Issuer(app, "editions/", sport="basketball", competition="nba")
    issuer.run()          # every issue due by now: issued, or said to be missed
    issuer.follow()       # the same, again and again, until stopped
    issuer.issues()       # what became of every issue, the earliest first

An issue is one edition of one day, made at one of the times ``SLOTS``
names: a week before, the evening before, the morning of the day, three
hours and half an hour before its first game. Each is made as of the
time it is due, from what was on record then, so making it a little
late changes nothing in it. It is kept in the folder's ``Editions``, and
what became of it is written once beside them, in ``issues/``:

``issued``
    Made, kept by its time and ``GRACE``, and read back whole. The record
    names the edition, and says what it was made from, when it was begun,
    made, kept and said to be issued, and by which code.
``missed``
    No edition of it kept within ``GRACE`` of the time it was due. It is
    never made later as though it had been issued then. One kept too
    late stays kept, and the record names it, as made and not as issued.

Each try is written down before its edition is kept, so a run stopped
after keeping it is finished by the next, with the times and code of the
try. A try that fails leaves nothing said of the issue, and the next run
tries again while it is still in time. A file that is broken stops only
the issue it belongs to, and is named, never written over.

What became of the issues as of a time is what had been written by then:
nothing written later is shown as of an earlier time.

A replay, run as of times gone by, keeps its editions and records in a
folder of their own, and each says it is a replay. Nothing is asked of
any source: only what is already on record is read. Nothing is graded,
and no record of what happened is written.
"""

import json
import os
import re
import time as clock_time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

from ...core import canonical, instant, stamp
from .application import Application
from .edition import LATE, Editions, changes, edition, rebuilt

GRACE = LATE / 2
"""How long after it is due an issue may still be made. Later, it is missed. Half of
``edition.LATE``, so one made in time is never taken for a reconstruction."""
SKEW = timedelta(seconds=1)
"""How far from its clock an issuer that publishes may be told it is."""
DRAWS, SEED = 4_000, 42


@dataclass(frozen=True)
class Slot:
    """A time an edition of a day is issued: some days before it at a time of the competition's
    clock, or some time before its first game as known then, or before each of its starts."""

    name: str
    days: int | None = None
    clock: str | None = None
    before: int | None = None
    """Seconds before the first game, or before each start."""
    each: bool = False
    """Before each start of the day, games starting together as one, not only the first."""

    def __post_init__(self):
        if not self.name or not self.name.replace("-", "").isalnum():
            raise ValueError("a slot's name is letters, digits and dashes")
        by_clock = self.days is not None and self.clock is not None
        if by_clock == (self.before is not None):
            raise ValueError(f"slot {self.name} is some days before at a time, or some time "
                             "before the first game, and one of them")  # fmt: skip
        if by_clock:
            time.fromisoformat(self.clock)
            if self.days < 0:
                raise ValueError(f"slot {self.name} is on the day or before it")
        elif self.before <= 0:
            raise ValueError(f"slot {self.name} is before the first game")
        if self.each and self.before is None:
            raise ValueError(f"slot {self.name} is before each start, so some time before it")

    def due(self, day: date, zone: ZoneInfo, first: datetime | None) -> datetime | None:
        """When it is due for a day, or None where it is before a first game not known."""
        if self.before is not None:
            return None if first is None else instant(first) - timedelta(seconds=self.before)
        local = datetime.combine(day - timedelta(days=self.days), time.fromisoformat(self.clock),
                                 tzinfo=zone)  # fmt: skip
        return local.astimezone(UTC)

    def issues(self, day: date, zone: ZoneInfo, starts: Iterable[datetime]) -> list["Issue"]:
        """Its issues of a day with games starting at these times: one, or one before each
        start, named by the start's time on the competition's clock."""
        starts = sorted(set(map(instant, starts)))
        if not self.each:
            at = self.due(day, zone, starts[0] if starts else None)
            first = starts[0] if starts and self.before is not None else None
            return [] if at is None else [Issue(day, self.name, at, first)]
        found, names = [], set()
        for start in starts:
            name = f"{self.name}-{start.astimezone(zone):%H%M}"
            if name in names:  # The clock put back: the same time twice in a day.
                name = f"{name}-{start:%H%M}z"
            names.add(name)
            found.append(Issue(day, name, start - timedelta(seconds=self.before), start))
        return found


class Issue(NamedTuple):
    """One issue: the day, the name of its slot, when it is due, and the start it is before."""

    day: date
    slot: str
    at: datetime
    start: datetime | None


SLOTS = (
    Slot("week", days=7, clock="09:00"),
    Slot("eve", days=1, clock="18:00"),
    Slot("morning", days=0, clock="09:00"),
    Slot("three-hours", before=3 * 3600),
    Slot("half-hour", before=30 * 60),
    Slot("start", before=30 * 60, each=True),
)
"""When an edition of a day is issued: a week before at 9 AM, the evening before at 6 PM, the
morning of the day at 9 AM, all by the competition's clock, three hours and half an hour before
the day's first game, and half an hour before each later start. Half an hour is when frozen
player forecasts are issued; an issuer given them uses their own lead time instead."""


def slots_for(lead: int | None = None) -> tuple[Slot, ...]:
    """The schedule ``SLOTS`` gives, with the issue before each start ``lead`` seconds before
    it, where another lead is given."""
    if lead is None:
        return SLOTS
    return tuple(Slot(x.name, before=lead, each=True) if x.each else x for x in SLOTS)


class Issuer:
    """Issues one competition's editions on a schedule, into a folder of editions.

    The schedule is fixed when it first runs: its slots, draws and seed
    are written down then, and a later run on other terms is refused. An
    issue due before it first ran is not on it.

    An issuer that publishes runs at the time of its clock, which is the
    time now unless a test says otherwise, and is told no other. An issue
    is issued only where its edition was kept by its time and ``GRACE``:
    when the edition was kept is what is checked, not when its try began.

    One opened with ``replay=True`` runs as of times gone by, never one
    still to come, into ``replay/`` in the folder: its editions and what
    became of each issue are kept apart from those published. Each run
    is taken as made at the time it is as of, and every record says it
    is a replay and a reconstruction.
    """

    def __init__(self, app: Application, folder: str | Path, *, sport: str | None = None,
                 competition: str | None = None, slots: Iterable[Slot] | None = None,
                 draws: int = DRAWS, seed: int = SEED,
                 clock: Callable[[], datetime] | None = None, replay: bool = False):  # fmt: skip
        s = app.select({k: v for k, v in (("sport", sport), ("competition", competition)) if v})
        self.app, self.sport, self.competition = app, s.sport, s.competition
        if slots is None:  # Before each start, when frozen player forecasts are issued.
            frozen = (app.frozen or {}).get((s.sport, s.competition))
            slots = slots_for(getattr(frozen, "lead", None))
        self.slots = tuple(slots)
        if not self.slots or len({x.name for x in self.slots}) != len(self.slots):
            raise ValueError("a schedule has slots, each with a name of its own")
        self.draws, self.seed, self.replay = draws, seed, bool(replay)
        base = Path(folder) / "replay" if self.replay else Path(folder)
        self.store = Editions(base)
        self.root = base / "issues" / self.sport / self.competition
        self.clock = clock or (lambda: datetime.now(UTC))

    # The schedule.

    def schedule(self) -> dict | None:
        path = self.root / "schedule.json"
        return _load(path) if path.exists() else None

    def _terms(self) -> dict:
        return {"slots": [asdict(x) for x in self.slots], "draws": self.draws, "seed": self.seed,
                "grace": GRACE.total_seconds(), "replay": self.replay}  # fmt: skip

    def _begin(self, now: datetime) -> datetime:
        """When the schedule began: written at the first run, and the same terms every run."""
        terms = self._terms()
        found = self.schedule()
        if found is None:
            _once(self.root / "schedule.json", {"started": stamp(now), **terms})
            found = self.schedule()
        if {k: found.get(k) for k in terms} != terms:
            raise ValueError(f"{self.root} issues on another schedule, begun "
                             f"{found['started']}: give its slots, draws and seed")  # fmt: skip
        return instant(found["started"])

    def due(self, now: datetime, day: date | None = None) -> list[Issue]:
        """Every issue of the days with games, or of one day, from the schedule known at a time,
        the earliest due first. One before a start that is due when another issue of its day is
        due is that issue."""
        place = self.app.places[(self.sport, self.competition)]
        # The games on record by then. Nothing is simulated to read them.
        season = place.read(min(max(now, place.start), place.end)).season
        zone = ZoneInfo(season.competition.zone)
        starts: dict[date, list[datetime]] = {}
        for x in season.fixtures:
            if x.starts is not None and x.status != "canceled":
                starts.setdefault(x.starts.astimezone(zone).date(), []).append(x.starts)
        found = []
        for d in sorted(starts):
            if day is not None and d != day:
                continue
            each = [x for slot in self.slots for x in slot.issues(d, zone, starts[d])]
            taken = {x.at for x, slot in zip(each, self._of(each), strict=True) if not slot.each}
            found += [x for x, slot in zip(each, self._of(each), strict=True)
                      if not (slot.each and x.at in taken)]  # fmt: skip
        return sorted(found, key=lambda x: (x.at, x.day, x.slot))

    def _of(self, found: Iterable[Issue]) -> list[Slot]:
        """The slot each issue is of."""
        named = {x.name: x for x in self.slots}
        return [named.get(x.slot) or next(s for s in self.slots if s.each and
                                          x.slot.startswith(f"{s.name}-")) for x in found]  # fmt: skip

    def _known_then(self, x: Issue) -> bool:
        """Whether the schedule known when an issue was due put it there: no issue is made by a
        schedule known only later."""
        if x.start is None:
            return True
        return x in self.due(x.at, x.day)

    def _asked(self, cutoff: datetime) -> dict:
        return {"sport": self.sport, "competition": self.competition, "cutoff": stamp(cutoff),
                "draws": self.draws, "seed": self.seed}  # fmt: skip

    # Running.

    def _now(self, now: datetime | str | None) -> datetime:
        """The time a run is as of: the clock's, or in a replay a time gone by."""
        clock = self.clock()
        if self.replay:
            if now is None:
                raise ValueError("a replay runs as of a time it is given")
            now = instant(now)
            if now > clock:
                raise ValueError(f"{stamp(now)} is still to come at {stamp(clock)}: a replay is "
                                 "only of times gone by")  # fmt: skip
            return now
        if now is None:
            return clock
        now = instant(now)
        if abs(now - clock) > SKEW:
            raise ValueError(f"an issuer that publishes runs at the time of its clock, "
                             f"{stamp(clock)}, not at {stamp(now)}: run as of another time as "
                             "a replay, into a folder of its own")  # fmt: skip
        return now

    def run(self, now: datetime | str | None = None) -> dict:
        """Every issue due by now: issued where its edition is kept in time, said to be missed
        where it is not, and the next one due. Nothing already written is written again."""
        now = self._now(now)
        started = self._begin(now)
        last = self._last()
        _replace(self.root / "ran.json", {"ran": stamp(now)})
        told = {"now": stamp(now), "replay": self.replay, "issued": [], "missed": [],
                "failed": [], "next": None}  # fmt: skip
        for x in self.due(now):
            if x.at < started or self._path(x).exists():
                continue
            if x.at > now:
                told["next"] = told["next"] or {"for": x.day.isoformat(), "slot": x.slot,
                                                "due": stamp(x.at)}  # fmt: skip
                continue
            try:
                if not self._known_then(x):
                    continue
                kind, record = self._one(x, now, last)
            except Exception as why:  # One that fails is tried again on the next run.
                told["failed"].append({"for": x.day.isoformat(), "slot": x.slot,
                                       "due": stamp(x.at), "why": f"{type(why).__name__}: {why}"})  # fmt: skip
            else:
                told[kind].append(record)
        return told

    def follow(self, *, until: datetime | None = None, every: float = 300.0,
               sleep: Callable[[float], None] = clock_time.sleep) -> None:  # fmt: skip
        """Run, then again at the next issue or after ``every`` seconds, whichever is sooner,
        until a time or until stopped."""
        if self.replay:
            raise ValueError("a replay runs as of the times it is given, not by the clock")
        while until is None or self.clock() < until:
            told = self.run()
            wait = every
            if told["next"] is not None:
                wait = min(wait, (instant(told["next"]["due"]) - self.clock()).total_seconds())
            sleep(max(wait, 1.0))

    def _one(self, x: Issue, now: datetime, last: datetime | None) -> tuple[str, dict]:
        """Settle one issue that is due: issued where an edition of it is kept in time, missed
        where none is and its time is over, else made now."""
        tried, found = self._tried(x)
        if found is not None and self._timely(*found):
            return "issued", self._issued(x, now, *found)
        reached = now if self.replay else self.clock()
        if found is None and reached <= x.at + GRACE:
            found, tried = self._make(x, now), True
            if self._timely(*found):
                return "issued", self._issued(x, now, *found)
        return "missed", self._missed(x, now, reached, last, tried, found)

    def _timely(self, begun: Mapping, made: Mapping, record: Mapping) -> bool:
        """Whether a try's edition was kept by its time and ``GRACE``, and not before what it is
        as of. In a replay, each run is taken as made at the time it is as of."""
        end = instant(begun["due"]) + GRACE
        if self.replay:
            return instant(begun["noticed"]) <= end
        return instant(record["edition"]["as_of"]) <= instant(record["kept"]) <= end

    def _tries(self, x: Issue) -> Path:
        return self.root / "tries" / x.day.isoformat() / x.slot

    def _tried(self, x: Issue) -> tuple[bool, tuple | None]:
        """Whether an issue was tried, and the edition the earliest try of it kept: read back
        and checked to be that try's. Only its own files are read."""
        tried = False
        for path in sorted(self._tries(x).glob("*.begun.json")):
            tried = True
            begun = _load(path)
            if (begun["for"], begun["slot"], begun["due"]) != (x.day.isoformat(), x.slot,
                                                                 stamp(x.at)):  # fmt: skip
                raise ValueError(f"{path} is a try of another issue")
            said = path.with_name(path.name.replace(".begun.", ".made."))
            if not said.exists():
                continue  # Stopped before its edition was made.
            made = _load(said)
            kept = self.store.folder / made["file"]
            if not kept.exists():
                continue  # Stopped before its edition was kept.
            record = self.store.at(kept)
            self._check(kept, begun, made, record)
            return True, (begun, made, record)
        return tried, None

    def _check(self, path: Path, begun: Mapping, made: Mapping, record: Mapping) -> None:
        """That a kept edition is the one a try made, of its issue, by the same code, and whole."""
        e = record["edition"]
        asked = {"scenario": {}, "turned": None, "draws": self.draws, "seed": self.seed}
        if (e["id"], e["for"], e["as_of"], e["asked"]) != (made["edition"], begun["for"],
                                                           begun["due"], asked):  # fmt: skip
            raise ValueError(f"{path} is not the edition its try made")
        if record["code"] != begun["code"]:
            raise ValueError(f"{path} was kept by other code than its try's")
        if sum(e["accounted"].values()) != len(e["games"]):
            raise ValueError(f"{path} does not account for every game of {e['for']}")

    def _make(self, x: Issue, now: datetime) -> tuple:
        """Make one issue's edition, write down the try, keep it, and read it back whole."""
        from ..version import running

        begun = {"for": x.day.isoformat(), "slot": x.slot, "due": stamp(x.at),
                 "noticed": stamp(now), "begun": stamp(self.clock()), "code": running(),
                 "replay": self.replay}  # fmt: skip
        name = f"{instant(begun['begun']).strftime('%Y%m%dT%H%M%S%fZ')}-{os.getpid()}"
        _once(self._tries(x) / f"{name}.begun.json", begun)
        s = self.app.select(self._asked(x.at))
        e = edition(self.app, s, day=x.day)
        e = e | {"changes": changes(e, self._before(x.day, x.at))}
        world = self.app.world(s)
        provider = world.before.plan.provider.name if world.before is not None else None
        path = self.store._path(e)
        made = {"edition": e["id"], "file": path.relative_to(self.store.folder).as_posix(),
                "made": stamp(self.clock()), "season": world.season.competition.season,
                "provider": provider}  # fmt: skip
        _once(self._tries(x) / f"{name}.made.json", made)
        self.store.keep(e, now=self.clock())
        record = self.store.at(path)
        if canonical(record["edition"]) != canonical(e):
            raise ValueError(f"{path} does not read back as the edition made")
        self._check(path, begun, made, record)
        return begun, made, record

    def _before(self, day: date, at: datetime) -> dict | None:
        """What an issue's edition is compared with: that of the latest issue before it of the
        same day, else of any day. One whose record or edition cannot be read is passed over,
        so a broken file of another issue stops none but its own."""
        found = []
        for path in self.root.glob("????-??-??/*.json"):
            try:
                r = _load(path)
                if r["kind"] == "issued" and instant(r["due"]) < at:
                    found.append(r)
            except (ValueError, KeyError, TypeError):
                continue
        found.sort(key=lambda r: (r["for"] != day.isoformat(), -instant(r["due"]).timestamp(),
                                  r["for"], r["slot"]))  # fmt: skip
        for r in found:
            try:
                e = self.store.at(self.store.folder / r["file"])["edition"]
            except (ValueError, KeyError, TypeError, OSError):
                continue
            if e["id"] == r["edition"]:
                return e
        return None

    def _issued(self, x: Issue, now: datetime, begun: Mapping, made: Mapping,
                record: Mapping) -> dict:  # fmt: skip
        """Say an issue was issued, with its edition's times and code: those of the try that
        made it, and what reads it back now apart."""
        from ..version import running

        e = record["edition"]
        said = {
            "for": x.day.isoformat(), "slot": x.slot, "due": stamp(x.at), "kind": "issued",
            **_before_start(x, e),
            "replay": self.replay, "edition": e["id"], "file": made["file"],
            "as_of": e["as_of"], "begun": begun["begun"], "made": made["made"],
            "kept": record["kept"], "noticed": stamp(now), "written": stamp(self.clock()),
            "rebuilt": self.replay or rebuilt(e["as_of"], record["kept"]),
            "selection": e["selection"], "simulation": e["simulation"],
            "season": made["season"], "provider": made["provider"],
            "watermarks": e["confidence"]["fresh"]["watermarks"],
            "code": record["code"], "recorded_by": running(), "why": e["why"],
        }  # fmt: skip
        _once(self._path(x), said)
        return said

    def _missed(self, x: Issue, now: datetime, reached: datetime, last: datetime | None,
                tried: bool, found: tuple | None) -> dict:  # fmt: skip
        minutes = int(GRACE.total_seconds() // 60)
        late = None
        if found is not None:
            _, made, record = found
            late = {"edition": record["edition"]["id"], "file": made["file"],
                    "kept": record["kept"]}  # fmt: skip
            why = (f"its edition was kept only at {record['kept']}: it is kept, as made, but not "
                   "as issued")  # fmt: skip
        elif tried:
            why = "every try while it was in time failed"
        elif now <= x.at + GRACE:
            why = f"the run from {stamp(now)} came to it only at {stamp(reached)}"
        elif last is None or last < x.at:
            gap = "it had not run before" if last is None else f"it last ran at {stamp(last)}"
            why = f"nothing ran from its time until {stamp(now)}: {gap}"
        else:
            why = "no run while it was in time came to it"
        said = {"for": x.day.isoformat(), "slot": x.slot, "due": stamp(x.at), "kind": "missed",
                "start": None if x.start is None else stamp(x.start), "replay": self.replay, "noticed": stamp(now), "written": stamp(self.clock()),
                "edition": None, "late": late,
                "why": f"not issued within {minutes} minutes of its time, as {why}. One made "
                       "now from what was known then would be a reconstruction, not issued "
                       "then"}  # fmt: skip
        _once(self._path(x), said)
        return said

    def _last(self) -> datetime | None:
        """When the run before this one began."""
        path = self.root / "ran.json"
        return instant(_load(path)["ran"]) if path.exists() else None

    def _path(self, x: Issue) -> Path:
        return self.root / x.day.isoformat() / f"{x.slot}.json"

    # Reading.

    def issues(self, until: datetime | None = None) -> list[dict]:
        """What became of every issue so far, the earliest due first."""
        return issues(self.store.folder, self.sport, self.competition, until)


def issues(folder: str | Path, sport: str, competition: str, until: datetime | None = None,
           ) -> list[dict]:  # fmt: skip
    """What became of every issue of a competition kept in a folder, the earliest due first.

    As of a time, only what had been written by then, so what is said as of a time is never
    changed by what is written after it. A replay is read by its own clock: as of a time, what
    it had come to by then. Each record said is checked against its file, its
    schedule, the try that made its edition and the edition, read back: one that does not
    agree is refused, by its file."""
    root = Path(folder) / "issues" / sport / competition
    paths = sorted(root.glob("????-??-??/*.json"))
    if not paths:
        return []
    store = Editions(folder)
    terms = _load(root / "schedule.json")
    said = "noticed" if terms.get("replay") else "written"
    found = []
    for path in paths:
        record = _load(path)
        try:
            written = instant(record[said])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{path} is not a record of an issue: it says not when it was "
                             f"{said}") from None  # fmt: skip
        if until is not None and written > until:
            continue
        _checked(store, root, terms, path, record)
        found.append(record)
    return sorted(found, key=lambda r: (instant(r["due"]), r["for"], r["slot"]))


def _checked(store: Editions, root: Path, terms: Mapping, path: Path, r: Mapping) -> None:
    """That a record of an issue is what its file, its schedule, its try and its edition say."""

    def wrong(why: str) -> ValueError:
        return ValueError(f"{path} is not a record of an issue as it was written: {why}")

    try:
        if (r["for"], r["slot"]) != (path.parent.name, path.stem):
            raise wrong("its day and slot are not those of its file")
        slot = next((x for x in terms["slots"] if x["name"] == r["slot"] or (
            x.get("each") and r["slot"].startswith(f"{x['name']}-"))), None)  # fmt: skip
        if slot is None:
            raise wrong("its slot is not on its schedule")
        if (slot["before"] is None) != (r["start"] is None) or (
            r["start"] is not None
            and instant(r["start"]) - instant(r["due"]) != timedelta(seconds=slot["before"])
        ):  # fmt: skip
            raise wrong("it is not due the time its slot gives before the start it names")
        if slot.get("each") and not re.fullmatch(
            rf"{re.escape(slot['name'])}-\d{{4}}(-\d{{4}}z)?", r["slot"]
        ):  # fmt: skip
            raise wrong("its name is not its slot's and a time")
        if r["replay"] != terms["replay"]:
            raise wrong("it is a replay where its schedule is not, or not where it is")
        due, written = instant(r["due"]), instant(r["written"])
        if written < due:
            raise wrong("it was written before it was due")
        if not due <= instant(r["noticed"]) <= written + SKEW:
            raise wrong("it was not come to between its time and when it was written")
        if r["kind"] == "missed":
            if r["edition"] is not None:
                raise wrong("it is missed, and names an edition")
            if r["late"] is not None:
                late = store.at(store.folder / r["late"]["file"])
                kept = instant(late["kept"])
                if (late["edition"]["id"], late["kept"]) != (r["late"]["edition"],
                                                            r["late"]["kept"]) or not (
                    r["replay"] or due + GRACE < kept <= written
                ):  # fmt: skip
                    raise wrong("the edition it names as kept too late is not that")
            return
        if r["kind"] != "issued":
            raise wrong("it is neither issued nor missed")
        record = store.at(store.folder / r["file"])
        e = record["edition"]
        held = {"edition": e["id"], "for": e["for"], "as_of": e["as_of"], "due": e["as_of"],
                "kept": record["kept"], "code": record["code"], "selection": e["selection"],
                "simulation": e["simulation"], "why": e["why"],
                "watermarks": e["confidence"]["fresh"]["watermarks"],
                "rebuilt": r["replay"] or rebuilt(e["as_of"], record["kept"])}  # fmt: skip
        for k, v in held.items():
            if r[k] != v:
                raise wrong(f"its {k} is not its edition's")
        if slot.get("each"):
            start = instant(r["start"])
            named = f"{slot['name']}-{start.astimezone(ZoneInfo(e['zone'])):%H%M}"
            if r["slot"] not in (named, f"{named}-{start:%H%M}z"):
                raise wrong("its name is not the time, on its competition's clock, of the start "
                            "it names")  # fmt: skip
        asked = {"scenario": {}, "turned": None, "draws": terms["draws"], "seed": terms["seed"]}
        if e["asked"] != asked:
            raise wrong("its edition was not asked on the terms of its schedule")
        kept = instant(record["kept"])
        if not (due <= kept <= written and (r["replay"] or kept <= due + GRACE)):
            raise wrong("its edition was not kept between its time and its grace, and before "
                        "it was said to be issued")  # fmt: skip
        if sum(e["accounted"].values()) != len(e["games"]):
            raise wrong("its edition does not account for every game of its day")
        if r["games"] != _before_start(Issue(None, r["slot"], due, r["start"] and instant(
                r["start"])), e)["games"] or r["games"] == []:  # fmt: skip
            raise wrong("the games it names before its start are not its edition's")
        tries = root / "tries" / r["for"] / r["slot"]
        when = instant(r["begun"]).strftime("%Y%m%dT%H%M%S%fZ")
        made = [_load(p) for p in sorted(tries.glob(f"{when}-*.made.json"))]
        if not [m for m in made if (m["edition"], m["file"], m["made"]) == (
                r["edition"], r["file"], r["made"])]:  # fmt: skip
            raise wrong("no try of it made its edition")
    except (KeyError, TypeError) as error:
        raise wrong(f"it lacks {error}") from None


def _before_start(x: Issue, e: Mapping) -> dict:
    """The start an issue is before, and its games as its edition knew them: the schedule its
    time was taken from, as it was known then."""
    if x.start is None:
        return {"start": None, "games": None}
    return {"start": stamp(x.start), "games": sorted(g["id"] for g in e["games"]
                                                    if g["starts"] == stamp(x.start))}  # fmt: skip


def _load(path: Path):
    """A file written whole, or why not, by its name."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path} is not whole: {error}") from None
    except FileNotFoundError:
        raise ValueError(f"{path} is not there") from None


def _once(path: Path, record: Mapping) -> None:
    """Write a record once, whole or not at all. One already there must be the same."""
    text = canonical(record) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{os.getpid()}.part")
    part.write_text(text, encoding="utf-8")
    try:
        os.link(part, path)
    except FileExistsError:
        if path.read_text(encoding="utf-8") != text:
            raise ValueError(f"{path} holds another record") from None
    finally:
        part.unlink()


def _replace(path: Path, record: Mapping) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{os.getpid()}.part")
    part.write_text(canonical(record) + "\n", encoding="utf-8")
    os.replace(part, path)


__all__ = ["GRACE", "SKEW", "SLOTS", "Issue", "Issuer", "Slot", "issues", "slots_for"]
