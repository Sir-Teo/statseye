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
    Made, kept and read back whole. The record names the edition and
    says when it was kept, what it was made from and by which code.
``missed``
    Not made within ``GRACE`` of the time it was due. It is never made
    later as though it had been issued then: a forecast made later from
    what was known then is a reconstruction, which ``Editions`` keeps
    apart by its two times, and the record says so.

A try that fails leaves nothing written for the issue but what was kept
whole, so the next run tries again while it is still in time. Nothing is
asked of any source: only what is already on record is read. Nothing is
graded, and no record of what happened is written.
"""

import json
import os
import time as clock_time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, instant, stamp
from .application import Application
from .edition import LATE, Editions, changes, edition

GRACE = LATE / 2
"""How long after it is due an issue may still be made. Later, it is missed. Half of
``edition.LATE``, so one made in time is never taken for a reconstruction."""
DRAWS, SEED = 4_000, 42


@dataclass(frozen=True)
class Slot:
    """A time an edition of a day is issued: some days before it at a time of the competition's
    clock, or some time before its first game as known then."""

    name: str
    days: int | None = None
    clock: str | None = None
    before: int | None = None
    """Seconds before the first game."""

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

    def due(self, day: date, zone: ZoneInfo, first: datetime | None) -> datetime | None:
        """When it is due for a day, or None where it is before a first game not known."""
        if self.before is not None:
            return None if first is None else instant(first) - timedelta(seconds=self.before)
        local = datetime.combine(day - timedelta(days=self.days), time.fromisoformat(self.clock),
                                 tzinfo=zone)  # fmt: skip
        return local.astimezone(UTC)


SLOTS = (
    Slot("week", days=7, clock="09:00"),
    Slot("eve", days=1, clock="18:00"),
    Slot("morning", days=0, clock="09:00"),
    Slot("three-hours", before=3 * 3600),
    Slot("half-hour", before=30 * 60),
)
"""When an edition of a day is issued: a week before at 9 AM, the evening before at 6 PM, the
morning of the day at 9 AM, all by the competition's clock, and three hours and half an hour
before the day's first game."""


class Issuer:
    """Issues one competition's editions on a schedule, into a folder of editions.

    The schedule is fixed when it first runs: its slots, draws and seed
    are written down then, and a later run on other terms is refused. An
    issue due before it first ran is not on it.

    ``clock`` gives the time an edition is kept, which is the time now
    unless a test says otherwise. Run as of a time gone by, as in a
    replay, each edition is kept at the time it is written, so it is a
    reconstruction, and says so.
    """

    def __init__(self, app: Application, folder: str | Path, *, sport: str | None = None,
                 competition: str | None = None, slots: Iterable[Slot] = SLOTS,
                 draws: int = DRAWS, seed: int = SEED,
                 clock: Callable[[], datetime] | None = None):  # fmt: skip
        s = app.select({k: v for k, v in (("sport", sport), ("competition", competition)) if v})
        self.app, self.sport, self.competition = app, s.sport, s.competition
        self.slots = tuple(slots)
        if not self.slots or len({x.name for x in self.slots}) != len(self.slots):
            raise ValueError("a schedule has slots, each with a name of its own")
        self.draws, self.seed = draws, seed
        self.store = Editions(folder)
        self.root = Path(folder) / "issues" / self.sport / self.competition
        self.clock = clock or (lambda: datetime.now(UTC))

    # The schedule.

    def schedule(self) -> dict | None:
        path = self.root / "schedule.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def _terms(self) -> dict:
        return {"slots": [asdict(x) for x in self.slots], "draws": self.draws, "seed": self.seed,
                "grace": GRACE.total_seconds()}  # fmt: skip

    def _begin(self, now: datetime) -> datetime:
        """When the schedule began: written at the first run, and the same terms every run."""
        terms = self._terms()
        found = self.schedule()
        if found is None:
            _once(self.root / "schedule.json", {"started": stamp(now), **terms})
            found = self.schedule()
        if {k: found[k] for k in terms} != terms:
            raise ValueError(f"{self.root} issues on another schedule, begun "
                             f"{found['started']}: give its slots, draws and seed")  # fmt: skip
        return instant(found["started"])

    def due(self, now: datetime) -> list[tuple[date, Slot, datetime]]:
        """Every issue of the days with games, from those of the schedule known at a time, the
        earliest due first."""
        place = self.app.places[(self.sport, self.competition)]
        # The games on record by then. Nothing is simulated to read them.
        season = place.read(min(max(now, place.start), place.end)).season
        zone = ZoneInfo(season.competition.zone)
        first: dict[date, datetime] = {}
        for x in season.fixtures:
            if x.starts is not None and x.status != "canceled":
                day = x.starts.astimezone(zone).date()
                first[day] = min(first.get(day, x.starts), x.starts)
        found = []
        for day in sorted(first):
            for slot in self.slots:
                at = slot.due(day, zone, first[day])
                if at is not None:
                    found.append((day, slot, at))
        return sorted(found, key=lambda d: (d[2], d[0], d[1].name))

    def _asked(self, cutoff: datetime) -> dict:
        return {"sport": self.sport, "competition": self.competition, "cutoff": stamp(cutoff),
                "draws": self.draws, "seed": self.seed}  # fmt: skip

    # Running.

    def run(self, now: datetime | str | None = None) -> dict:
        """Every issue due by now: made where it is still in time, said to be missed where it
        is not, and the next one due. Nothing already written is written again."""
        now = instant(now) if now is not None else self.clock()
        started = self._begin(now)
        last = self._last()
        told = {"now": stamp(now), "issued": [], "missed": [], "failed": [], "next": None}
        for day, slot, at in self.due(now):
            if at < started or self._path(day, slot).exists():
                continue
            if at > now:
                told["next"] = told["next"] or {"for": day.isoformat(), "slot": slot.name,
                                                "due": stamp(at)}  # fmt: skip
                continue
            kept = self._kept(day, at)
            if kept is None and now - at > GRACE:
                told["missed"].append(self._missed(day, slot, at, now, last))
                continue
            try:
                told["issued"].append(self._issue(day, slot, at, now, kept))
            except Exception as why:  # One that fails is tried again on the next run.
                told["failed"].append({"for": day.isoformat(), "slot": slot.name,
                                       "due": stamp(at), "why": f"{type(why).__name__}: {why}"})  # fmt: skip
        _replace(self.root / "ran.json", {"ran": stamp(now)})
        return told

    def follow(self, *, until: datetime | None = None, every: float = 300.0,
               sleep: Callable[[float], None] = clock_time.sleep) -> None:  # fmt: skip
        """Run, then again at the next issue or after ``every`` seconds, whichever is sooner,
        until a time or until stopped."""
        while until is None or self.clock() < until:
            told = self.run()
            wait = every
            if told["next"] is not None:
                wait = min(wait, (instant(told["next"]["due"]) - self.clock()).total_seconds())
            sleep(max(wait, 1.0))

    def _kept(self, day: date, at: datetime) -> str | None:
        """An edition of an issue kept already, by a run stopped before it could say so."""
        asked = {"scenario": {}, "turned": None, "draws": self.draws, "seed": self.seed}
        found = [r["id"] for r in self.store.all(self.sport, self.competition, day.isoformat())
                 if r["as_of"] == stamp(at) and r["asked"] == asked]  # fmt: skip
        return found[0] if found else None

    def _before(self, e: Mapping) -> dict | None:
        """What an edition is compared with: the latest kept before it of the same day, asked the
        same way, so each issue says what changed since the one before; else of any day."""
        earlier = [r for r in self.store.all(self.sport, self.competition, e["for"])
                   if r["asked"] == e["asked"] and instant(r["as_of"]) < instant(e["as_of"])]  # fmt: skip
        if not earlier:
            return self.store.before(e)
        return self.store.read(self.sport, self.competition, earlier[-1]["id"])

    def _issue(self, day, slot, at: datetime, now: datetime, kept: str | None) -> dict:
        """Make one issue's edition, keep it, read it back whole, and only then say so. One kept
        already, by a run stopped before it could say so, is read back instead."""
        from ..version import running

        s = self.app.select(self._asked(at))
        if kept is None:
            e = edition(self.app, s, day=day)
            e = e | {"changes": changes(e, self._before(e))}
            path = self.store.keep(e, now=self.clock())
        else:
            e = self.store.read(self.sport, self.competition, kept)
            path = self.store._path(e)
        back = self.store.read(self.sport, self.competition, e["id"])
        if canonical(back) != canonical(e):
            raise ValueError(f"{path} does not read back as the edition made")
        if sum(back["accounted"].values()) != len(back["games"]):
            raise ValueError(f"{path} does not account for every game of {day}")
        (r,) = [r for r in self.store.all(self.sport, self.competition, back["for"])
                if r["id"] == e["id"]]  # fmt: skip
        world = self.app.world(s)
        provider = world.before.plan.provider.name if world.before is not None else None
        record = {
            "for": day.isoformat(), "slot": slot.name, "due": stamp(at), "kind": "issued",
            "noticed": stamp(now), "edition": e["id"],
            "file": str(Path(r["path"]).relative_to(self.store.folder)),
            "kept": r["kept"], "rebuilt": r["rebuilt"], "as_of": back["as_of"],
            "selection": back["selection"], "simulation": back["simulation"],
            "season": world.season.competition.season, "provider": provider,
            "watermarks": back["confidence"]["fresh"]["watermarks"],
            "code": running(), "why": back["why"],
        }  # fmt: skip
        _once(self._path(day, slot), record)
        return record

    def _missed(self, day, slot, at: datetime, now: datetime, last: datetime | None) -> dict:
        minutes = int(GRACE.total_seconds() // 60)
        if last is None or last < at:
            gap = "it had not run before" if last is None else f"it last ran at {stamp(last)}"
            why = f"nothing ran from its time until {stamp(now)}: {gap}"
        else:
            why = "every try while it was in time failed"
        record = {"for": day.isoformat(), "slot": slot.name, "due": stamp(at), "kind": "missed",
                  "noticed": stamp(now), "edition": None,
                  "why": f"not issued within {minutes} minutes of its time, as {why}. One made "
                         "now from what was known then would be a reconstruction, not issued "
                         "then"}  # fmt: skip
        _once(self._path(day, slot), record)
        return record

    def _last(self) -> datetime | None:
        path = self.root / "ran.json"
        return (
            instant(json.loads(path.read_text(encoding="utf-8"))["ran"]) if path.exists() else None
        )

    def _path(self, day: date, slot: Slot) -> Path:
        return self.root / day.isoformat() / f"{slot.name}.json"

    # Reading.

    def issues(self) -> list[dict]:
        """What became of every issue so far, the earliest due first."""
        return issues(self.store.folder, self.sport, self.competition)


def issues(folder: str | Path, sport: str, competition: str, until: datetime | None = None,
           ) -> list[dict]:  # fmt: skip
    """What became of every issue of a competition kept in a folder, the earliest due first.
    Each issued one has its edition read back and checked.

    As of a time, only what was so by then: an issue kept by then, or one missed by then, its
    grace over with none kept."""
    store = Editions(folder)
    found = []
    for path in sorted((Path(folder) / "issues" / sport / competition).glob("*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if until is not None and (
            instant(record["kept"]) > until if record["kind"] == "issued"
            else instant(record["due"]) + GRACE > until
        ):  # fmt: skip
            continue
        if record["kind"] == "issued":
            store.read(sport, competition, record["edition"])
        found.append(record)
    return sorted(found, key=lambda r: (instant(r["due"]), r["for"], r["slot"]))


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


__all__ = ["GRACE", "SLOTS", "Issuer", "Slot", "issues"]
