"""Which records to predict from where nobody said: what is here, how old each is, and which is
taken.

Records are as old as what they last heard, whenever they were copied or read. So of the records
of what is on, those are taken that heard the latest. Where two heard equally late, the kind that
is named first in ``KINDS`` is taken. Nothing is taken by its name, by the order of a folder or
by the time a file was written.

Records that end with games which had begun and have no result cannot be forecast from. They are
read up to the last noon at which nothing was missing, and that is said.

Every record is read where it lies. A service's ledgers are copied into a folder of their own
before they are opened, and nothing is asked of anybody outside.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import stamp
from ..future import Unsupported
from .application import Place
from .predict import FRESH, _complete, _says

KINDS = ("recorded", "archive")
"""Where two heard equally late, the earlier of these is taken: a service's own records hold
what was heard while a game was on, and an archive holds results alone."""

SERVICE, FOLLOWER = Path(".archives/live-nba"), Path(".archives/follow-nba")
SOCCER, TENNIS = Path(".archives/soccer-match-event-dataset"), Path(".archives/tennis_pointbypoint")
"""Where the saved records lie when nobody says otherwise."""

UNREADABLE = (Unsupported, ValueError, OSError, KeyError, sqlite3.Error)


@dataclass(frozen=True)
class Found:
    """Records that were looked at: what they are, how late they heard, and why they cannot be
    used where they cannot."""

    kind: str
    title: str
    where: tuple[str, ...]
    place: Place | None = field(default=None, compare=False, repr=False)
    why: str | None = None
    heard: datetime | None = None
    """The last moment anything was heard of by them."""
    at: datetime | None = None
    """The moment they are read up to: their end, or the last noon at which nothing was missing."""
    games: Mapping[str, int] = field(default_factory=dict)
    whole: Callable[[], Place] | None = field(default=None, compare=False, repr=False)

    @property
    def usable(self) -> bool:
        return self.why is None and self.place is not None

    def open(self) -> Place:
        """The place to predict from, with everything that is left out while only looking."""
        if not self.usable:
            raise Unsupported(f"{self.title} cannot be used: {self.why}")
        return self.whole() if self.whole is not None else self.place

    def told(self, wall: datetime) -> dict:
        season = self.usable and self.place.read(self.place.end).season
        says = lambda at: at and season and _says(at, season)  # noqa: E731
        return {"kind": self.kind, "title": self.title, "where": list(self.where), "why": self.why,
                "heard": self.heard and stamp(self.heard), "heard_says": says(self.heard),
                "age": age(self.heard, wall), "end": self.usable and stamp(self.place.end) or None,
                "at": self.at and stamp(self.at), "at_says": says(self.at),
                "short": bool(self.usable and self.at != self.place.end), "games": dict(self.games)}  # fmt: skip


def heard(place: Place) -> datetime | None:
    """The last moment anything was heard of any game by these records."""
    known = [f.known_at for f in place.read(place.end).season.fixtures
             if f.known_at is not None and f.known_at <= place.end]  # fmt: skip
    return max(known, default=None)


def age(heard: datetime | None, wall: datetime) -> dict | None:
    """How old records are at a moment, by what they last heard, in words that say no more than
    is known."""
    if heard is None:
        return None
    gone = max(wall - heard, timedelta(0))
    s = gone.total_seconds()
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= 2 * size or unit == "minute" and s >= size:
            n = int(s // size)
            says = f"{n} {unit}{'' if n == 1 else 's'}"
            break
    else:
        says = "less than a minute"
    return {"seconds": int(s), "says": says, "current": gone <= FRESH}


def probe(kind: str, title: str, where: Iterable, make: Callable[[], Place],
          whole: Callable[[], Place] | None = None, *, named: bool = False) -> Found:  # fmt: skip
    """Records looked at. One that cannot be opened is kept, with why, and never left out
    without a word. ``named`` takes the title the records give themselves once they are open."""
    if kind not in KINDS:
        raise ValueError(f"records are one of {', '.join(KINDS)}")
    where = tuple(str(w) for w in where)
    try:
        place = make()
        if place.open is None or place.invented:
            raise Unsupported("it is made up, and of nothing that is on")
        season = place.read(place.end).season
    except UNREADABLE as x:
        return Found(kind, title, where, why=str(x).strip() or type(x).__name__)
    zone = ZoneInfo(season.competition.zone)
    silent = sum(f.status == "unresolved" for f in season.fixtures)
    at = _complete(place, zone) if silent or place.rebuilt else place.end
    games = {"settled": len(season.settled), "left": sum(f.remaining for f in season.fixtures),
             "unresolved": silent}  # fmt: skip
    if named:
        title = place.title if kind == "recorded" else f"{place.title}, from an archive"
    return Found(kind, title, where, place, None, heard(place), at, games, whole)


def taken(found: Iterable[Found]) -> Found | None:
    """The records that heard the latest, of those that can be used. None where none can."""
    usable = [f for f in found if f.usable and f.heard is not None]
    if not usable:
        return None
    return max(usable, key=lambda f: (f.heard, -KINDS.index(f.kind)))


def years(data: str | Path) -> list[int]:
    """The seasons an NBA archive has a schedule of, the latest first."""
    found = (re.fullmatch(r"schedule-(\d{4})\.parquet", p.name) for p in Path(data).glob("*"))
    return sorted((int(m[1]) for m in found if m), reverse=True)


def _archive(into: Path, year: int, *, data, plays) -> Found:
    from .places import archived

    def make(who: bool) -> Place:
        name = f"nba-{year}{'' if who else '-looked'}.sqlite"
        return archived(into / name, year, data=data, plays=plays, who=who)

    return probe("archive", f"The NBA season of {year - 1}–{year % 100:02d}, from an archive",
                 [data], lambda: make(False), lambda: make(True), named=True)  # fmt: skip


def on(into: str | Path, *, service: str | Path = SERVICE, follower: str | Path = FOLLOWER,
       data: str | Path = ".data/nba", plays: Iterable = ()) -> list[Found]:  # fmt: skip
    """Every record of the NBA season that is on, of those kept here: the saved ledgers of the
    recorded service, and the latest season of the archive."""
    from . import recorded

    into, plays, found = Path(into), list(plays), []
    where = (Path(service), Path(follower))

    def copied() -> Place:
        for folder in where:
            if not folder.is_dir():
                raise Unsupported(f"there is no folder {folder}")
        recorded.snapshot(*where, into / "saved")
        return recorded.nba(into / "saved", data=data)

    into.mkdir(parents=True, exist_ok=True)
    found.append(probe("recorded", "The recorded NBA service, as saved", where, copied, named=True))
    if held := years(data):
        found.append(_archive(into, held[0], data=data, plays=plays))
    else:
        found.append(Found("archive", "The NBA archive", (str(data),),
                           why=f"{data} holds no schedule of any season"))  # fmt: skip
    return found


def gone(into: str | Path, *, apart: Iterable[str] = (), data: str | Path = ".data/nba",
         plays: Iterable = (), soccer: str | Path | None = SOCCER,
         tennis: str | Path | None = TENNIS) -> list[Found]:  # fmt: skip
    """The seasons gone by that are kept here: every season of the NBA archive but those named in
    ``apart``, which are on, and the public soccer and tennis archives where they are there."""
    from .places import slam, soccer_league
    from .soccer import COUNTRIES, LEAGUES

    into, plays, apart = Path(into), list(plays), {str(a) for a in apart}
    into.mkdir(parents=True, exist_ok=True)
    found = [_archive(into, y, data=data, plays=plays) for y in years(data) if str(y) not in apart]
    if soccer is not None:
        soccer = Path(soccer)
        for country in COUNTRIES:
            name = "Premier League" if country == "england" else LEAGUES[country].name

            def league(country=country) -> Place:
                if not soccer.is_dir():
                    raise Unsupported(f"there is no folder {soccer}")
                return soccer_league(into / f"soccer-{country}.sqlite", soccer, country)

            found.append(probe("archive", f"The {name} season of 2017–18, from an archive",
                               [soccer], league, named=True))  # fmt: skip
    if tennis is not None:
        tennis = Path(tennis)

        def draw() -> Place:
            if not tennis.is_dir():
                raise Unsupported(f"there is no folder {tennis}")
            return slam(into / "tennis.sqlite", tennis)

        found.append(probe("archive", "The public archive of tennis points", [tennis], draw,
                           named=True))  # fmt: skip
    return found


def told(found: Iterable[Found], pick: Found | None, past: Iterable[Found] = ()) -> Callable:
    """What was looked at and what was taken, as a moment on the wall finds it."""
    found, past = list(found), list(past)

    def at(wall: datetime) -> dict:
        return {"taken": pick and pick.told(wall),
                "others": [{**f.told(wall), "less": _less(f, pick)} for f in found if f is not pick],
                "gone": [f.told(wall) for f in past],
                "rule": "The records that heard the latest are taken, whenever they were copied. "
                        "Where two heard equally late, a service's own come before an archive."}  # fmt: skip

    return at


def _less(f: Found, pick: Found | None) -> str | None:
    """Why usable records were not the ones taken."""
    if not f.usable or pick is None:
        return None
    if f.heard is None:
        return "nothing was heard of any game by them"
    if f.heard < pick.heard:
        return f"they last heard {age(f.heard, pick.heard)['says']} before the ones taken"
    return "they heard as late, and are of a kind that comes after"


def words(body: Mapping) -> str:
    """What was looked at and taken, in lines."""
    out, pick = [], body["taken"]
    if pick is None:
        out.append("No records of anything that is on can be used.")
    else:
        out.append(f"Taken: {pick['title']}.")
        if pick["heard_says"]:
            out.append(
                f"  The last it heard is of {pick['heard_says']}, {pick['age']['says']} ago."
            )
        if pick["short"]:
            n = pick["games"]["unresolved"]
            out.append(f"  It is read up to {pick['at_says']}: {n} game{'' if n == 1 else 's'} that had "
                       "begun by its end had no result.")  # fmt: skip
    for f in body["others"]:
        out.append(f"Not taken: {f['title']}. " + (f"It cannot be used: {f['why']}." if f["why"]
                                                   else cap(f["less"]) + "."))  # fmt: skip
    for f in body["gone"]:
        out.append(
            f"Gone by: {f['title']}" + (f". It cannot be used: {f['why']}." if f["why"] else ".")
        )
    return "\n".join(out)


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


__all__ = ["FOLLOWER", "KINDS", "SERVICE", "SOCCER", "TENNIS", "Found", "age", "gone", "heard", "on",
           "probe", "taken", "told", "words", "years"]  # fmt: skip
