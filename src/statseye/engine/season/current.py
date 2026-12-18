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
- the last prediction is ``REFRESH`` old.

To predict, the watch pins the ledgers: it copies them, read only, into a pin
of its own, as ``recorded.snapshot`` does. The watermarks read before the
copy, those read after it and those of the copies must be the same. Where the
service wrote meanwhile, the watch copies again, up to ``TRIES`` times; after
that it says the pin could not be made, and predicts nothing from a mix of
two states.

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

All four come from one simulation, which each answer names, so any two
chances read together are from the same draws.

Each prediction is kept with the watermarks and cutoff it was made from, so
the same inputs read again give the same editions. The editions are kept in
``editions/``, read back, and only then is the prediction said to be there,
at the time taken then. Every tick is written down in ``checks.jsonl``, with
where the service stood, what was made, or why nothing was.

``status`` is read as of a time, from what had been written by then. For each
answer it says:

- when it was calculated and from what;
- when it was there;
- whether it is still current, or why not: newer input not yet taken in, the
  day turned, a game began, too old, or no check since;
- why it is unavailable, where it is;
- for each game, since when its prediction has been what it is.

A season that cannot be simulated is shown beside the last one that was,
which is never said to be current. ``delivery`` counts the ticks and
predictions, the pins refused and the failures. For every prediction that
took in something new, it gives how long it took from the newest thing
received to the prediction being there. It lists the spans with no check,
and how long after each the predictions were current again. ``coverage``
counts, for every distinct game watched, what was there before it started.

A watch on a clock of its own is a replay: what it says was there by a time
is what a watch running then would have had, not what one did, and every
count of it says so.

Nothing is written to the service's ledgers or to the follower's. Nothing is
asked of any source, nothing is graded, and nothing learns anything.
"""

import hashlib
import json
import os
import shutil
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from . import recorded
from .application import Application
from .edition import Editions, edition
from .frozen import PROJECTED
from .issue import _compact, _load, _once

TRIES = 3
"""How many times a pin is copied while the service writes, before none is made."""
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
FORMAT = 1
CALLED_OFF = ("postponed", "canceled", "cancelled")
NOTHING = "nothing came in since the last prediction"
MOVING = "while it was copied"


class Watch:
    """Predictions kept current from one service, read only, in a folder of their own.

    ``opener`` makes a place of a pin, as ``recorded.nba`` does; ``frozen``
    is the frozen player forecasts, where there are any. A watch given a
    clock is a replay unless ``replay`` says otherwise. The terms, with
    ``refresh`` and ``gap``, are fixed when the watch first ticks in its
    folder: a later tick on other terms is refused, and every reader of the
    folder reads by them.
    """

    def __init__(self, service: str | Path, follower: str | Path, folder: str | Path, *,
                 opener: Callable[[Path], object], frozen=None, draws: int = DRAWS,
                 seed: int = SEED, clock: Callable[[], datetime] | None = None,
                 replay: bool | None = None, tries: int = TRIES, keep: int = KEEP,
                 refresh: timedelta = REFRESH, gap: timedelta = GAP):  # fmt: skip
        self.service, self.follower, self.folder = Path(service), Path(follower), Path(folder)
        for name, held in (("service", self.service), ("follower", self.follower)):
            if self.folder.resolve().is_relative_to(held.resolve()):
                raise ValueError(f"{self.folder} is in the {name}'s folder: a watch keeps its "
                                 "own")  # fmt: skip
        if tries < 1 or keep < 1:
            raise ValueError("a watch copies at least once, and keeps at least one pin")
        self.opener, self.frozen, self.draws, self.seed = opener, frozen, draws, seed
        self.replay = clock is not None if replay is None else replay
        self.clock = clock or (lambda: datetime.now(UTC))
        self.tries, self.keep, self.refresh, self.gap = tries, keep, refresh, gap
        self.store = Editions(self.folder / "editions")

    # Terms.

    def _terms(self) -> dict:
        return {"service": str(self.service.resolve()), "follower": str(self.follower.resolve()),
                "draws": self.draws, "seed": self.seed, "replay": self.replay,
                "refresh": self.refresh.total_seconds(), "gap": self.gap.total_seconds(),
                "format": FORMAT}  # fmt: skip

    def _kept(self) -> dict:
        """The terms the folder was watched on, which every reader of it reads by, so that all
        say the same of it; or, before any tick, this watch's own."""
        path = self.folder / "watch.json"
        return _load(path) if path.exists() else self._terms()

    def _begin(self, now: datetime) -> None:
        path, terms = self.folder / "watch.json", self._terms()
        if not path.exists():
            _once(path, {"started": stamp(now), **terms})
        found = _load(path)
        if {k: found.get(k) for k in terms} != terms:
            raise ValueError(f"{self.folder} watches on other terms, begun {found['started']}: "
                             "give its service, follower, draws, seed, clock, refresh and "
                             "gap")  # fmt: skip

    # Ticking.

    def tick(self) -> dict:
        """Read where the service stands, and predict again where anything came in, the day
        turned or the last prediction is old. Says what it did, and writes it down."""
        now = instant(self.clock())
        self._begin(now)
        marks = recorded.stands(self.service, self.follower)
        last = _latest(self.made())
        told = {"at": stamp(now), "watermarks": marks, "made": None, "why": None}
        if last is not None and not _stale(last, marks, now, self.refresh):
            return self._check(told | {"why": NOTHING})
        try:
            pin, into = self._pin(now)
        except _Moving as why:
            return self._check(told | {"watermarks": why.marks, "why": str(why)})
        try:
            record = self._predict(now, pin, into)
        except Exception as why:  # One that fails is said, and the next tick tries again.
            return self._check(told | {"why": f"{type(why).__name__}: {why}"})
        finally:
            self._prune()
        return self._check(told | {"watermarks": pin["watermarks"], "made": record["name"]})

    def follow(self, *, until: datetime | None = None, every: float = 60.0,
               sleep: Callable[[float], None] | None = None) -> None:  # fmt: skip
        """Tick, then again after ``every`` seconds, until a time or until stopped."""
        import time

        sleep = sleep or time.sleep
        while until is None or instant(self.clock()) < until:
            self.tick()
            sleep(every)

    def _pin(self, now: datetime) -> tuple[dict, Path]:
        """The ledgers copied as they stood still: the watermarks read before the copy, after it
        and of the copies the same. Its cutoff is taken once the first are read, so everything
        they count was received by then. Copied again while the service writes, up to
        ``tries`` times."""
        after = None
        for n in range(self.tries):
            into = self.folder / "pins" / f"{_compact(now)}-{n}"
            if into.exists():
                shutil.rmtree(into)  # Left by a tick stopped while it copied.
            before = recorded.stands(self.service, self.follower)
            pin = recorded.snapshot(self.service, self.follower, into, clock=self.clock)
            after = recorded.stands(self.service, self.follower)
            if before == after == pin["watermarks"]:
                return pin, into
            shutil.rmtree(into)
        raise _Moving(f"the service was written {MOVING}, {self.tries} times: nothing is "
                      "predicted from what it held at no one time", after)  # fmt: skip

    def _predict(self, now: datetime, pin: Mapping, into: Path) -> dict:
        """Tonight, tomorrow, the season and the players, from one pin, kept with its inputs."""
        from ..version import running

        place = self.opener(into)
        frozen = {place.key: self.frozen} if self.frozen is not None else {}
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
                       "pin": into.name, "newest": _newest(into, cutoff)},
            "settled": settled,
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

    def _prune(self) -> None:
        """Keep the latest pins only: each prediction keeps what it was made from."""
        folder = self.folder / "pins"
        for old in (sorted(folder.iterdir()) if folder.exists() else [])[: -self.keep]:
            shutil.rmtree(old)

    # Reading.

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

    def status(self, as_of: datetime | None = None) -> dict:
        """Each answer as of a time, from what had been written by then, by the terms the
        folder was watched on: see the module."""
        kept = self._kept()
        return status(self.made(as_of), self.checks(as_of), as_of,
                      refresh=timedelta(seconds=kept["refresh"]),
                      gap=timedelta(seconds=kept["gap"]))  # fmt: skip

    def coverage(self, as_of: datetime | None = None) -> dict:
        """Every distinct game watched, from what had been written by a time: see
        ``coverage``."""
        return coverage(self.made(as_of), replay=self._kept()["replay"])


class _Moving(Exception):
    """The service wrote while it was copied, every time. Says where it stood at the last."""

    def __init__(self, why: str, marks: Mapping):
        super().__init__(why)
        self.marks = marks


def _latest(made: list[dict]) -> dict | None:
    return made[-1] if made else None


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


def _players(e: Mapping) -> dict | None:
    p = e["players"]
    if not p:
        return None
    return {"status": p["status"], "why": p["why"], "accounted": p["accounted"]}


def status(made: list[dict], checks: list[dict], as_of: datetime | None = None, *,
           refresh: timedelta = REFRESH, gap: timedelta = GAP) -> dict:  # fmt: skip
    """Each answer of the latest prediction, as of a time; see the module."""
    if not checks:
        return {"as_of": as_of and stamp(instant(as_of)), "replay": None, "answers": None,
                "delivery": None, "why": "nothing was checked by then"}  # fmt: skip
    seen = checks[-1]
    at = instant(as_of) if as_of is not None else instant(seen["written"])
    last = _latest(made)
    answers = {}
    if last is None:
        why = seen["why"] or "nothing was predicted by then"
        answers = {name: {"status": "unavailable", "why": why} for name in ANSWERS}
    else:
        stale = _stale(last, seen["watermarks"], at, refresh)
        if at - instant(seen["at"]) > gap:
            stale.append("not checked since")
        newer = next((c for c in checks if instant(c["at"]) > instant(last["at"])
                      and c["watermarks"] != last["inputs"]["watermarks"]), None)  # fmt: skip
        for name in ANSWERS:
            a = last["answers"][name]
            why = a.get("why") if name != "players" else None
            answers[name] = {
                "status": "unavailable" if why else "stale" if stale else "current",
                "why": why, "stale": stale, "made": last["at"],
                "calculated": last["inputs"]["cutoff"], "available": last["available"],
                "inputs": last["inputs"]["watermarks"], "checked": seen["at"],
                "behind": None if newer is None else {"seen": newer["at"],
                                                      "watermarks": newer["watermarks"]},
                **{k: a[k] for k in ("day", "edition", "simulation") if k in a},
            }  # fmt: skip
            if name in ("tonight", "tomorrow"):
                answers[name]["games"] = {id: {"kind": g["kind"], "why": g["why"],
                                               "since": _since(made, name, id)}
                                          for id, g in a["games"].items()}  # fmt: skip
        if last["answers"]["season"]["why"]:
            usable = next((r for r in reversed(made) if not r["answers"]["season"]["why"]), None)
            answers["season"]["last_simulated"] = None if usable is None else {
                "status": "stale", "made": usable["at"],
                "calculated": usable["inputs"]["cutoff"], "available": usable["available"],
                "edition": usable["answers"]["season"]["edition"],
                "simulation": usable["answers"]["season"]["simulation"]}  # fmt: skip
    return {"as_of": stamp(at), "replay": bool(made and made[-1]["replay"]), "answers": answers,
            "delivery": delivery(made, checks, gap=gap), "why": None}  # fmt: skip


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
    gaps = []
    for n, (a, b) in enumerate(zip(checks, checks[1:], strict=False)):
        if instant(b["at"]) - instant(a["at"]) > gap:
            back = next((c for c in checks[n + 1 :] if c["made"] or c["why"] == NOTHING), None)
            again = None if back is None else _again(back, made)
            gaps.append({"from": a["at"], "to": b["at"],
                         "seconds": (instant(b["at"]) - instant(a["at"])).total_seconds(),
                         "current_again": again, "recovery": None if again is None else
                         (instant(again) - instant(b["at"])).total_seconds()})  # fmt: skip
    failed = [
        c["why"] for c in checks if c["why"] and c["why"] != NOTHING and MOVING not in c["why"]
    ]
    return {
        "checks": len(checks), "predictions": len(made),
        "unpinned": sum(1 for c in checks if c["why"] and MOVING in c["why"]),
        "failed": len(failed), "failures": dict(Counter(failed)),
        "latency": None if not took else {"took_in": len(took), "median": median(took),
                                          "most": max(took)},
        "gaps": gaps,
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
    said; and whether its players were projected before then. A game called off, or named once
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
        row = {
            "game": id, "names": sorted({i for _, _, i, _ in seen}), "starts": g["starts"],
            "status": g["status"], "day": day, "days": sorted({d for _, d, _, _ in seen}),
            "left": left, "there": before[0][0]["available"] if before else None,
            "forecast": next((x["available"] for x, h in before if h["kind"] == "forecast"),
                             None),
            "last": None if last is None else {"kind": last["kind"], "why": last["why"]},
            "players": next((x["available"] for x, h in before if h["players"] == PROJECTED),
                            None),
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


__all__ = ["ANSWERS", "DRAWS", "ENDED", "GAP", "KEEP", "REFRESH", "SEED", "TRIES", "Watch", "coverage",
           "delivery", "status"]  # fmt: skip
