"""A season gone by, lived through from a day in it.

    app = Traveller([archived(path, 2026, data=..., plays=...)])
    app.act({"do": "begin", "at": "2026-02-01T17:00:00Z"})
    app.act({"do": "choose", "team": "1610612744", "what": "reaches first_round",
             "remembers": "no"})
    app.act({"do": "estimate", "chance": 0.7, "change": "losing all three this week"})
    app.act({"do": "check", "games": 3, "least": 3})
    app.act({"do": "advance", "by": "week"})

A ``Clock`` says what time it is in the season. It is no choice of the
page's: the records themselves refuse to be read later than it, so no
view, link or question gets past it. A ``Traveller`` is the application
with such a clock, on one competition at a time, and the rounds somebody
plays on it.

A round begins on some day. It asks for a chance before it shows one, and
again each time the clock is moved. What was said stays said: every answer
is kept with the moment it was given of, however the clock is moved after.
A check is fixed to the games it was made of. What is put in otherwise is
looked at in the selection, as everywhere, and no answer can be given of it.

Several people can play a round together (see ``party``). Then each of them
answers, and nobody is told what the others said until all of them have.

Every step goes into a ``Journal``, and a round is what its steps come to.
Nothing here asks a source, or any other computer, for anything.
"""

import inspect
import json
import os
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time, timedelta
from itertools import combinations
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, instant, stamp
from ..future import Unsupported
from . import challenge, party
from .application import Application, Place, Selection
from .predictions import _Asker
from .record import record
from .settle import NO, OPEN, YES, ahead, came_about, listed, settled, standing
from .timeline import Records
from .workspace import Scenario

DAYS = 7
"""How far ahead the coming games are listed, in days."""
MOST = 5
"""How many games a check can be made of."""
SILENT = timedelta(days=3)
"""How long the result of a game is waited for."""
TEXT = 2000
"""The longest reason that is kept, in characters."""
FREE = ("shell", "travel", "record")
"""What can be looked at before an answer is given: what happened, and no forecast."""
NEVER = {
    "research": "what is on record is listed there for the whole season",
    "published": "nothing was published of it", "timeline": "nothing was published of it",
    "editions": "no editions are kept of it", "issued": "no editions are kept of it",
    "slate": "no editions are kept of it", "coverage": "no editions are kept of it",
    "page/service": "no service is running for it",
}  # fmt: skip
MEMORY = ("no", "partly", "yes")
SAID = ("chance", "low", "high", "basis", "why")
"""What is kept of an answer."""


# The clock.


class Ahead(Unsupported):
    """Something later than the clock was asked for."""


class Clock:
    """What time it is in the season. Everything read by it stops there."""

    def __init__(self, now: datetime, zone: str = "UTC"):
        self.now, self.zone = instant(now), ZoneInfo(zone)

    def says(self) -> str:
        now = self.now.astimezone(self.zone)
        hour = "noon" if (now.hour, now.minute) == (12, 0) else f"{now:%-I:%M %p}"
        return f"{hour} on {now:%B %-d, %Y}"

    def by(self, at) -> datetime:
        at = instant(at)
        if at > self.now:
            raise Ahead(f"the clock here stands at {self.says()}. Nothing later is told")
        return at


class Timed(Records):
    """Records that cannot be read later than a clock stands.

    ``unset`` says which games were only added once the season was on. The
    records have them from the first, so they are kept back until they begin.
    """

    def __init__(self, records: Records, clock: Clock, unset: Callable | None = None):
        super().__init__(records.competition, records.sources, identity=records.identity)
        self.clock, self.unset = clock, unset

    def read(self, cutoff, watermarks=None):
        at = self.clock.by(cutoff)
        reading = super().read(at, watermarks)
        if not (untold := self._untold(reading.season)):
            return reading
        held = tuple(f for f in reading.season.fixtures if f.id not in untold)
        return replace(reading, season=replace(reading.season, fixtures=held))

    def _untold(self, season) -> frozenset[str]:
        if self.unset is None:
            return frozenset()
        return frozenset(f.id for f in season.fixtures if self.unset(f.id)
                         and (f.starts is None or f.starts > season.cutoff))  # fmt: skip

    def untold(self, cutoff) -> frozenset[str]:
        if self.unset is None:
            return frozenset()
        return self._untold(super().read(self.clock.by(cutoff)).season)

    def results(self, before, after, watermarks=None, **how):
        self.clock.by(after.cutoff)
        known = {f.id for s in (before, after) for f in s.fixtures}
        return [w for w in super().results(before, after, watermarks, **how)
                if w.fixture.id in known]  # fmt: skip

    def between(self, after, until) -> bool:
        return super().between(after, self.clock.by(until))

    def arrived(self, after, until) -> list:
        return super().arrived(after, (self.clock.by(until[0]), *until[1:]))


def clocked(place: Place, clock: Clock) -> Place:
    """A competition as it was at the clock, and no more of it than that.

    What was put together afterwards has the names of people only from the
    games whose play lists were saved. Which games those are is later
    knowledge, so a name is told once such a game is over, and not before.
    """
    now = clock.now
    people = dict(place.people)
    for k in ("lines", "reports", "floors"):
        people[k] = tuple(x for x in people.get(k, ()) if x.known_at <= now)
    met = {who for floor in people["floors"] for who in floor.lineups.players()}
    if not place.rebuilt:
        met |= {x.participant for k in ("lines", "reports") for x in people[k]}
    teams = set(place.records.competition.ids)
    names = {k: v for k, v in place.names.items() if k in met or k in teams}
    numbers = {k: v for k, v in place.numbers.items() if v in met}
    if place.people:
        people["names"] = {k: v for k, v in (people.get("names") or {}).items() if k in names}
        if people.get("numbers"):
            people["numbers"] = {k: v for k, v in people["numbers"].items() if v in met}

    def actions(id: str):
        told = place.actions(id)
        if told is None:
            return None
        held = tuple(a for a in told.actions if a.available_at and a.available_at <= clock.now)
        return told._replace(actions=held) if held else None

    return replace(
        place, open=lambda: Timed(place.open(), clock, place.unset), end=now, opening=now,
        people=people if place.people else {}, names=names, numbers=numbers, planned=(),
        actions=place.actions and actions, partial=None,
    )  # fmt: skip


# The steps.


class Journal:
    """Every step anybody took, in order, in one file of a folder, or in memory without one.

    A line is added for each and none is changed. A last line that was cut
    off in the writing is passed over, and what comes next starts a new one.
    """

    def __init__(self, folder: str | Path | None = None):
        self.path = None if folder is None else Path(folder) / "rounds.jsonl"
        self.steps: list[dict] = []
        self.cut = 0
        """Lines that could not be read."""
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists():
                self._read()

    def _read(self) -> None:
        for line in self.path.read_text(encoding="utf-8").split("\n"):
            if not line:
                continue
            try:
                step = json.loads(line)
            except ValueError:
                self.cut += 1
                continue
            if step.get("n") != len(self.steps) + 1:
                raise ValueError(f"{self.path}: step {len(self.steps) + 1} is missing")
            self.steps.append(step)

    def add(self, step: Mapping) -> dict:
        made = json.loads(canonical({"n": len(self.steps) + 1, **step}))
        if self.path is not None:
            whole = not self.path.exists() or self.path.read_bytes()[-1:] in (b"", b"\n")
            with open(self.path, "ab") as file:
                file.write(("" if whole else "\n").encode() + (canonical(made) + "\n").encode())
                file.flush()
                os.fsync(file.fileno())
        self.steps.append(made)
        return made


@dataclass
class Round:
    """What the steps of one round come to."""

    id: int
    place: tuple[str, str]
    opening: datetime
    now: datetime
    begun: str
    """When it was begun, by the clock on the wall."""
    last: str
    """When its last step was taken, by the same."""
    again: int | None = None
    """The round this one is another go at."""
    team: str | None = None
    what: str | None = None
    remembers: str | dict | None = None
    stops: list[datetime] = field(default_factory=list)
    """Every moment the clock stood at, in the order it came to them."""
    answers: list[dict] = field(default_factory=list)
    week: bool = False
    """Whether a few more predictions are asked for each week."""
    asks: list[dict] = field(default_factory=list)
    """What else is to be predicted (see ``challenge``), with the moment it was asked at."""
    said: list[dict] = field(default_factory=list)
    """Every answer to one of those."""
    marks: dict[tuple, str] = field(default_factory=dict)
    """Whether things went the way that was reasoned, by what was asked and who answered. ``main``
    is the question."""
    players: list[str] = field(default_factory=list)
    """Who plays it, where several people do. Empty where one person does."""
    checks: list[dict] = field(default_factory=list)
    moves: list[dict] = field(default_factory=list)
    open: datetime | None = None
    """Up to when forecasts are shown: the latest moment an answer was given or declined of."""
    changes: dict[str, dict] = field(default_factory=dict)
    """Results that went another way in a history beside this one, by game."""
    left: bool = False

    @property
    def locked(self) -> bool:
        return self.open is None or self.open < self.now

    @property
    def step(self) -> str:
        """What is waited for."""
        if self.left:
            return "begin"
        return "choose" if self.team is None else "estimate" if self.locked else "open"

    @property
    def waiting(self) -> list[str]:
        """Who of several people has still to answer at this moment."""
        done = {a["player"] for a in self.answers if instant(a["at"]) == self.now}
        return [p for p in self.players if p not in done] if self.locked else []

    def sealed(self, answer: Mapping) -> bool:
        """Whether an answer is not to be told yet, since somebody else has still to give theirs."""
        return bool(self.players) and (self.open is None or instant(answer["at"]) > self.open)

    @property
    def told(self) -> list[dict]:
        """The answers to the question that can be told."""
        return [a for a in self.answers if not self.sealed(a)]

    def owed(self, player: str | None = None) -> list[dict]:
        """What was asked at the moment the clock stands at, and not answered yet by somebody."""
        done = {s["ask"] for s in self.said if s["player"] == player}
        return [a for a in self.asks if instant(a["at"]) == self.now and a["id"] not in done]

    @property
    def pending(self) -> list[dict]:
        """What was asked at the moment the clock stands at, and not answered yet by everybody."""
        owed = {a["id"] for p in self.players or [None] for a in self.owed(p)}
        return [a for a in self.asks if a["id"] in owed]


def rounds(steps: Iterable[Mapping]) -> list[Round]:
    """The rounds some steps come to, the earliest first."""
    made: dict[int, Round] = {}
    furthest: dict[tuple, datetime] = {}
    shown: dict[tuple, datetime] = {}

    def latest(held: Mapping, place: tuple, who: str | None) -> datetime | None:
        """The latest of somebody's. Who plays alone gives no name, and may be any of them."""
        return max((at for (p, name), at in held.items()
                    if p == place and (who is None or name in (None, who))), default=None)  # fmt: skip

    for s in steps:
        what, at = s["do"], s.get("at") and instant(s["at"])
        if what == "begin":
            made[s["round"]] = Round(s["round"], tuple(s["place"]), at, at, s["wall"], s["wall"],
                                     again=s.get("again"), stops=[at])  # fmt: skip
            if s.get("again"):
                old = made[s["again"]]
                r = made[s["round"]]
                r.team, r.what, r.week, r.players = old.team, old.what, old.week, old.players
                r.remembers = dict.fromkeys(r.players, "yes") if r.players else "yes"
                _asked(r, s)
            continue
        r = made[s["round"]]
        r.last = s["wall"]
        if what == "choose":
            r.team, r.what, r.remembers = s["team"], s["what"], s["remembers"]
            r.week, r.players = bool(s.get("week")), list(s.get("players") or ())
            _asked(r, s)
        elif what in ("estimate", "skip"):
            who = s.get("player")
            known, seen = latest(furthest, r.place, who), latest(shown, r.place, who)
            when = {"n": s["n"], "at": stamp(r.now), "wall": s["wall"], "player": who}
            # A forecast of that day that was shown in an earlier round has been seen as well.
            knew = {"before_forecast": r.locked and (seen is None or seen < r.now),
                    "before_results": known is None or known <= r.now}  # fmt: skip
            r.answers.append({
                **when, "skipped": what == "skip", **{k: s.get(k) for k in SAID},
                "change": s.get("change"), **knew,
            })  # fmt: skip
            passed = (
                [{"ask": a["id"], "passed": True} for a in r.owed(who)] if what == "skip" else []
            )
            for one in (*s.get("also", ()), *passed):
                r.said.append({
                    **when, "ask": one["ask"], "passed": bool(one.get("passed")),
                    **{k: one.get(k) for k in SAID}, **knew,
                })  # fmt: skip
            if not r.waiting:
                r.open = max(r.now, r.open or r.now)
                for p in r.players or [None]:
                    shown[r.place, p] = max(shown.get((r.place, p), r.open), r.open)
        elif what == "check":
            r.checks.append({k: s[k] for k in ("n", "team", "games", "least")}
                            | {"at": stamp(r.now)})  # fmt: skip
        elif what in ("advance", "rewind"):
            r.moves.append({"do": what, "from": stamp(r.now), "to": stamp(at), "by": s.get("by"),
                            "why": s.get("why")})  # fmt: skip
            r.now = at
            if at not in r.stops:
                r.stops.append(at)
            _asked(r, s)
        elif what == "mark":
            r.marks[s["ask"], s.get("player")] = s["held"]
        elif what == "change":
            r.changes[s["game"]] = s["result"]
        elif what == "restore":
            for game in s["games"]:
                r.changes.pop(game, None)
        elif what == "leave":
            r.left = True
        else:
            raise ValueError(f"step {s['n']} is of no kind that is known: {what!r}")
        for p in r.players or [None]:
            furthest[r.place, p] = max(furthest.get((r.place, p), r.now), r.now)
    return list(made.values())


def _asked(r: Round, step: Mapping) -> None:
    r.asks += [{"id": f"{step['n']}.{k}", "at": stamp(r.now), **a}
               for k, a in enumerate(step.get("asks") or (), 1)]  # fmt: skip


def returns(made: Iterable[Round]) -> dict:
    """How often another round was played: at once, on the day of the one before it, and on a
    later day. The day is the one on the wall. A round counts once something was answered in it."""
    played = [r for r in made if any(not a["skipped"] for a in r.answers)]
    found = Counter(rounds=len(played), same_day=0, later_day=0)
    for one, two in zip(played, played[1:], strict=False):
        later = _wall(two.begun) > _wall(one.last)
        found["later_day" if later else "same_day"] += 1
    days = {_wall(x) for r in played for x in (r.begun, *(a["wall"] for a in r.answers))}
    return {**found, "days": len(days)}


def _wall(text: str):
    return datetime.fromisoformat(text).date()


# What is known at a moment, without a forecast.


def questions(rules) -> list[dict]:
    """What can be asked of every team, from the rules alone. The field comes first."""
    found = []
    if rules.bracket is not None:
        names, proper = list(rules.bracket.rounds), rules.bracket.field
        first = names.index(proper)
        if rules.ranking is None:
            names, first = names[1:], 0  # Everybody in a draw plays in its first round.
        for r in (*names[first:], None, *names[:first]):
            if r is None:
                found.append({"what": "champion", "words": "wins the title", "note": ""})
                continue
            called = [x.replace("play_in", "play-in").replace("_", " ") for x in (r, names[0])]
            how = f"It counts by whatever way they get there, also by the {called[1]}"
            found.append({"what": f"reaches {r}", "words": f"plays in the {called[0]}",
                          "note": how if first and r == proper else ""})  # fmt: skip
    for name in rules.places:
        words = {"champion": "wins the title", "relegated": "is relegated",
                 "top-four": "finishes in the top four"}.get(
            name, f"finishes {name.replace('_', ' ')}")  # fmt: skip
        if name not in [q["what"] for q in found]:
            found.append({"what": name, "words": words, "note": ""})
    return found


def picks(season) -> list[dict]:
    """A few teams to begin with, each by a rule that looks at nothing later than the season does.

    Where two fit a rule alike it is the one that plays first, and then the one listed first.
    """
    if season.competition.ranking is None:
        return _drawn(season)
    share = {}
    for t, row in season.table().items():
        played = row.won + row.drew + row.lost
        share[t] = (row.won + row.drew / 2) / played if played else 0.5
    middle = sorted(share.values())[len(share) // 2]
    soon = {t: ahead(season, t, DAYS) for t in share}
    rules = (
        ("middle", "nearest the middle of the table", lambda t: abs(share[t] - middle)),
        ("busy", "with the most games in the next seven days", lambda t: -len(soon[t])),
        ("end", "furthest from the middle of the table, where a week may change little",
         lambda t: -abs(share[t] - middle)),
    )  # fmt: skip
    found, taken = [], set()
    off = {t for f in season.fixtures if f.status == "postponed" for t in f.sides}
    if put := [t for t in share if t in off and soon[t]]:
        rules = (("put_off", "with a game that was put off", lambda t: t not in put), *rules)
    for key, words, rank in rules:
        left = [t for t in share if t not in taken and soon[t]]
        if left:
            order = {t: n for n, t in enumerate(season.competition.ids)}
            team = min(left, key=lambda t: (rank(t), soon[t][0].starts, order[t]))
            taken.add(team)
            found.append({"rule": key, "words": words, "team": team})
    return found


def _drawn(season) -> list[dict]:
    """The same for a draw, which has no table: by how hard the way so far was."""
    soon = {t: held for t in season.competition.ids if (held := ahead(season, t, DAYS))}
    lost = {t: sum((f.result.away if f.home == t else f.result.home) or 0 for f in season.fixtures
                   if t in f.sides and f.result is not None) for t in soon}  # fmt: skip
    order = {t: n for n, t in enumerate(season.competition.ids)}
    found = []
    for key, words, way in (
        ("hard", "who has lost the most sets on the way here", -1),
        ("easy", "who has lost the fewest sets on the way here", 1),
    ):
        left = [t for t in soon if t not in [x["team"] for x in found]]
        if left:
            team = min(left, key=lambda t: (way * lost[t], soon[t][0].starts, order[t]))
            found.append({"rule": key, "words": words, "team": team})
    return found


def _noon(day, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(12), tzinfo=zone).astimezone(UTC)


def _moment(text: str, zone: ZoneInfo) -> datetime:
    """A moment as it was written, or noon there of a day."""
    if not isinstance(text, str):
        raise ValueError("a moment is written out, such as 2026-02-01")
    return _noon(datetime.fromisoformat(text).date(), zone) if len(text) == 10 else instant(text)


def _words(text) -> str | None:
    if text is not None and (not isinstance(text, str) or len(text) > TEXT):
        raise ValueError(f"words are kept up to {TEXT:,} characters")
    return (text or "").strip() or None


def _given(*, chance=None, low=None, high=None, why=None, basis=None) -> dict:
    """An answer as it is kept: a chance or a range, what it rests on, and why in words."""
    given = {k: v for k, v in (("chance", chance), ("low", low), ("high", high)) if v is not None}
    if set(given) not in ({"chance"}, {"low", "high"}):
        raise ValueError("give a chance, or the low and the high end of a range")
    for v in given.values():
        if type(v) not in (int, float) or not 0 <= v <= 1:
            raise ValueError("a chance is from 0 to 100%")
    if "low" in given and given["low"] >= given["high"]:
        raise ValueError("the low end of a range is below its high end")
    basis = [] if basis is None else basis
    if not isinstance(basis, (list, tuple)) or not set(basis) <= set(challenge.BASES):
        raise ValueError(f"an answer rests on some of: {', '.join(challenge.BASES)}")
    return {**{k: float(v) for k, v in given.items()}, "why": _words(why),
            "basis": [k for k in challenge.BASES if k in basis]}  # fmt: skip


# The application with a clock.


class _Nothing:
    """In place of what is kept by name, which would be there whatever the clock says."""

    body: Mapping = {"questions": {}, "scenarios": {}}

    def put(self, *_) -> None:
        raise Unsupported("nothing is kept by name in a season that is travelled. What you "
                          "answer is kept with its round")  # fmt: skip


class Traveller(Application):
    """The application on one competition at a time, with a clock and the rounds played by it.

    ``wall`` gives the time of day where somebody sits, which says whether a
    round was played at once or on another day, and nothing else.
    """

    def __init__(self, places: Iterable[Place], *, folder: str | Path | None = None,
                 patience: float | None = None, wall: Callable[[], datetime] | None = None,
                 warm: bool = True):  # fmt: skip
        self.whole = {p.key: p for p in places if p.open is not None and p.provider is not None}
        if not self.whole:
            raise ValueError("give at least one competition that has a season")
        first = next(iter(self.whole.values()))
        self.clock = Clock(first.start, first.records.competition.zone)
        super().__init__([clocked(first, self.clock)], patience=patience)
        self.kept = _Nothing()
        self.journal, self._step = Journal(folder), threading.RLock()
        self.wall = wall or (lambda: datetime.now().astimezone())
        self._warms, self._warming = warm, threading.Lock()
        self.came: dict[tuple, tuple] = {}
        """What came of things that were asked, by the moment it was looked at. See ``record``."""
        self._set()

    # Where it stands.

    @property
    def rounds(self) -> list[Round]:
        return rounds(self.journal.steps)

    @property
    def round(self) -> Round | None:
        """The round that is on."""
        made = self.rounds
        return made[-1] if made and not made[-1].left else None

    def _set(self) -> None:
        """Puts the clock and the competition where the steps have them."""
        r = self.round
        if r is not None and r.place not in self.whole:
            raise ValueError(f"the round that is on is of {' '.join(r.place)}, which is not here")
        key = r.place if r else next(iter(self.places))
        place = self.whole[key]
        now = r.now if r else place.start
        if key in self.places and self.clock.now == now and self.places[key].end == now:
            return
        if key in self.places:
            self.clock.now = now
        else:
            # What still reads the other one goes on by its own clock.
            self.clock = Clock(now, place.records.competition.zone)
        self.places = {key: clocked(place, self.clock)}

    def at(self, cutoff: datetime):
        """The season as it was at a moment the clock has reached."""
        return next(iter(self.places.values())).read(instant(cutoff)).season

    def select(self, body: Mapping | None = None) -> Selection:
        body = {k: v for k, v in (body or {}).items() if v is not None}
        if "cutoff" in body:
            self.clock.by(body["cutoff"])
        return super().select(body)

    def allows(self, name: str, selection: Selection) -> None:
        if name in FREE:
            return
        if name in NEVER:
            raise Unsupported(f"this is not shown in a season that is travelled: {NEVER[name]}")
        r = self.round
        if r is None or r.team is None:
            raise Unsupported("choose a day, a team and a question first")
        if r.open is None or selection.cutoff > r.open:
            raise Unsupported("a forecast is shown once you have given a chance of your own, or "
                              "said that you would rather not")  # fmt: skip

    def answer(self, view: str, selection: Selection, **asked) -> dict:
        if view not in FREE:
            return _bare(super().answer(view, selection, **asked))
        body = {"view": view, "selection": selection.to_dict(), "selection_id": selection.id}
        body["data"] = {"shell": _shell, "travel": travel, "record": record}[view](
            self, selection, **asked
        )
        return json.loads(json.dumps(body, allow_nan=False))

    # Taking a step.

    def act(self, body: Mapping) -> dict:
        """Takes one step, and says where that leads. ``after`` is the last step the page knew of.

        A step that cannot be taken is refused, and then nothing has changed.
        """
        if not isinstance(body, Mapping):
            raise ValueError("a step is an object")
        body = dict(body)
        do, after, chosen = (body.pop(k, None) for k in ("do", "after", "selection"))
        take = {"begin": self._begin, "choose": self._choose, "estimate": self._estimate,
                "skip": self._skip, "check": self._check, "advance": self._advance,
                "rewind": self._rewind, "reset": self._reset, "leave": self._leave,
                "mark": self._mark, "change": self._change, "restore": self._restore}.get(do)  # fmt: skip
        if take is None:
            raise ValueError(f"{do!r} is no step")
        if extra := sorted(set(body) - set(inspect.signature(take).parameters)):
            raise ValueError(f"{do} takes no {', '.join(extra)}")
        with self._step:
            if after is not None and after != len(self.journal.steps):
                raise Unsupported("something was done since in another window. Look again first")
            chosen = chosen or {}
            if do in ("estimate", "advance", "check") and any(
                chosen.get(k) for k in ("scenario", "turned")
            ):
                raise Unsupported("you are in a season that did not happen. Go back to the one "
                                  "that did first")  # fmt: skip
            step = take(**body)
            self.journal.add({"do": do, "wall": self.wall().isoformat(timespec="seconds"), **step})
            self._set()
            self._warm()
            return self.answer("travel", self.select())

    def _on(self, chosen: bool = True) -> Round:
        r = self.round
        if r is None or (chosen and r.team is None):
            raise Unsupported("choose a day first" if r is None else "choose a team first")
        return r

    def _begin(self, at=None, sport=None, competition=None) -> dict:
        whole = [p for k, p in self.whole.items()
                 if sport in (None, k[0]) and competition in (None, k[1])]  # fmt: skip
        if not whole:
            raise KeyError(f"no {competition or 'competition'} of {sport or 'any sport'} is here")
        place = whole[0]
        if at is None:
            raise ValueError("say on which day to begin")
        zone = ZoneInfo(place.records.competition.zone)
        at = _moment(at, zone)
        if at < place.start:
            raise Unsupported(f"it begins on {place.start.astimezone(zone):%B %-d, %Y}")
        if at >= place.end:
            raise Unsupported("nothing is on record that far on")
        return {"round": len(self.rounds) + 1, "place": list(place.key), "at": stamp(at)}

    @property
    def people(self) -> list[str]:
        """Everybody who has played a round with others, the latest first."""
        return list(dict.fromkeys(p for r in reversed(self.rounds) for p in r.players))

    def _choose(self, team=None, what=None, remembers=None, week=False, players=None) -> dict:
        r = self._on(False)
        if r.team is not None:
            raise Unsupported("the question of this round is settled. Begin another for another")
        rules = self.at(r.now).competition
        team = rules.team(str(team)).id
        if what not in [q["what"] for q in questions(rules)]:
            raise ValueError(f"{what!r} is not asked of a team here")
        if (stands := came_about(self.at(r.now), team, what)) != OPEN:
            raise Unsupported("that is settled already: "
                              + ("it has come about" if stands == YES else "it can no longer be"))  # fmt: skip
        if players is not None:
            spelled = {p.casefold(): p for p in self.people}
            known = lambda p: spelled.get((x := party.spaced(p)).casefold(), x)  # noqa: E731
            players = [known(p) for p in party.named(players)]
            told = remembers if isinstance(remembers, Mapping) else {}
            told = {known(k): v for k, v in told.items() if isinstance(k, str)}
            if set(told) != set(players) or not all(v in MEMORY for v in told.values()):
                raise ValueError("say of each of you whether they remember how it went: "
                                 + ", ".join(MEMORY))  # fmt: skip
            remembers = {p: told[p] for p in players}
        elif remembers not in MEMORY:
            raise ValueError(f"say whether you remember how it went: {', '.join(MEMORY)}")
        if not isinstance(week, bool):
            raise ValueError("say whether to predict more each week, yes or no")
        more = {"week": True, "asks": challenge.asks(self.at(r.now), team, what, opening=True)}
        return {"round": r.id, "team": team, "what": what, "remembers": remembers,
                **({"players": players} if players else {}), **(more if week else {})}  # fmt: skip

    def _who(self, r: Round, player, answers: bool = True) -> dict:
        """Which of several people a step is of."""
        if not r.players:
            if player is not None:
                raise ValueError("one person plays this round, and no name goes with it")
            return {}
        if player not in r.players:
            raise ValueError(f"say which of them it is: {', '.join(r.players)}")
        if answers and r.locked and player not in r.waiting:
            raise Unsupported(f"{player} has answered. It stays closed until everybody has")
        return {"player": player}

    def _estimate(self, chance=None, low=None, high=None, change=None, why=None, basis=None,
                  also=(), player=None) -> dict:  # fmt: skip
        r = self._on()
        who = self._who(r, player)
        given = _given(chance=chance, low=low, high=high, why=why, basis=basis)
        change = _words(change)
        if not change and not any(a["player"] == player for a in r.answers):
            raise ValueError("say what would change your mind. That nothing would is an answer too")
        return {"round": r.id, **who, **given, "change": change, **self._also(r, also, player)}

    def _also(self, r: Round, also, player: str | None) -> dict:
        """The answers to what else was asked. All that is asked at this moment has one, or is passed."""
        if not isinstance(also, (list, tuple)) or not all(isinstance(x, Mapping) for x in also):
            raise ValueError("the other answers are a list of them")
        known, season = {a["id"]: a for a in r.asks if instant(a["at"]) <= r.now}, self.at(r.now)
        done = []
        for one in also:
            if extra := sorted(set(one) - {"ask", "passed", *SAID}):
                raise ValueError(f"an answer takes no {', '.join(extra)}")
            id = one.get("ask")
            if id not in known or id in [x["ask"] for x in done]:
                raise ValueError(f"{id!r} is not asked here, or is answered twice")
            if challenge.stands(known[id], season) != OPEN:
                raise Unsupported("one of these is settled already")
            if one.get("passed"):
                done.append({"ask": id, "passed": True})
                continue
            made = _given(**{k: one.get(k) for k in SAID})
            if not made["basis"] and not made["why"]:
                raise ValueError("say what each answer rests on, if only that it is a feeling")
            done.append({"ask": id, **made})
        if left := [a for a in r.owed(player) if a["id"] not in [x["ask"] for x in done]]:
            raise ValueError(f"{len(left)} more {'is' if len(left) == 1 else 'are'} asked. "
                             "Give a chance for each, or pass")  # fmt: skip
        return {"also": done} if done else {}

    def _skip(self, player=None) -> dict:
        r = self._on()
        if not r.locked:
            raise Unsupported("the forecast is shown already")
        return {"round": r.id, **self._who(r, player)}

    def _check(self, games=None, least=None) -> dict:
        r = self._on()
        if r.locked:
            raise Unsupported("give your own chance first")
        if type(games) is not int or type(least) is not int or not 1 <= least <= games <= MOST:
            raise ValueError(f"a check is winning some of the next 1 to {MOST} games")
        found = ahead(self.at(r.now), r.team)[:games]
        if len(found) < games:
            raise Unsupported(f"{len(found)} of their games are on the schedule now")
        return {"round": r.id, "team": r.team, "games": [f.id for f in found], "least": least}

    def _advance(self, by=None, to=None) -> dict:
        r = self._on()
        if r.locked:
            raise Unsupported("give your own chance first, or say that you would rather not")
        place = self.whole[r.place]
        if r.now >= place.end:
            raise Unsupported("the season is over")
        zone, why = ZoneInfo(place.records.competition.zone), None
        noon = lambda n: _noon(r.now.astimezone(zone).date() + timedelta(days=n), zone)  # noqa: E731
        first = 0 if noon(0) > r.now else 1
        if to is not None:
            at = _moment(to, zone)
            if at <= r.now:
                raise ValueError("that is not later than it is now")
        elif by == "day":
            at = noon(first)
        elif by == "week":
            at = noon(first + 6)
        elif by == "game":
            at, why = self._played(place, r, (noon(first + n) for n in range(400)))
        else:
            raise ValueError("the clock goes on by a game, a day or a week, or to a day")
        at = min(at, place.end)
        return {"round": r.id, "at": stamp(at), "by": by or "to", "why": why,
                **self._more(place, r, at)}  # fmt: skip

    def _more(self, place: Place, r: Round, at: datetime) -> dict:
        """What else to predict from a moment on, where it is asked for and the last of it is over."""
        if not r.week:
            return {}
        season = Timed(place.open(), Clock(at), place.unset).read(at).season
        if any(challenge.stands(a, season) == OPEN for a in r.asks if a["kind"] == "games"):
            return {}
        return {"asks": challenge.asks(season, r.team, r.what)}

    def _mark(self, ask=None, held=None, player=None) -> dict:
        """Whether it went the way somebody had reasoned. It can be said once it is settled."""
        r = self._on()
        if held not in challenge.HELD:
            raise ValueError(f"say whether it went as you reasoned: {', '.join(challenge.HELD)}")
        who, season = self._who(r, player, answers=False), self.at(r.now)
        if ask == "main":
            stands = came_about(season, r.team, r.what)
            said = [a for a in r.told if a["player"] == player and not a["skipped"]
                    and instant(a["at"]) <= r.now]  # fmt: skip
        else:
            held_ = next((a for a in r.asks if a["id"] == ask and instant(a["at"]) <= r.now), None)
            if held_ is None:
                raise ValueError(f"{ask!r} is not asked here")
            stands = challenge.stands(held_, season)
            said = [s for s in r.said if s["ask"] == ask and s["player"] == player
                    and not s["passed"] and not r.sealed(s)]  # fmt: skip
        if stands not in (YES, NO):
            raise Unsupported("that is not settled yet")
        if not said:
            raise Unsupported("you gave no answer to that")
        return {"round": r.id, **who, "ask": ask, "held": held}

    def _change(self, game=None, winner=None, home=None, away=None) -> dict:
        """A game that is over is to have gone another way, in a history beside this one."""
        r = self._on()
        f = listed(self.at(r.now), str(game))
        if f is None or f.status != "settled":
            raise Unsupported("only a game that is over by now can have gone another way")
        if (winner is None) == (home is None and away is None):
            raise ValueError("say who won it, or the score")
        if winner is not None:
            team = self.at(r.now).competition.team
            told = {"winner": None if winner == "draw" else team(str(winner)).id}
            same = f.result.winner == {f.home: 1, f.away: -1, None: 0}.get(told["winner"])
        else:
            if type(home) is not int or type(away) is not int:
                raise ValueError("a score is two whole numbers")
            told = {"home": home, "away": away}
            same = (home, away) == (f.result.home, f.result.away)
        if same:
            raise ValueError("that is how it went")
        told["rewrite"] = True
        Scenario(force={f.id: told}).apply(self.at(r.now))  # Refuses what cannot be.
        return {"round": r.id, "game": self._called(r, f) or f.id, "result": told}

    def _restore(self, game=None) -> dict:
        """One of them, or all, as it was."""
        r, season = self._on(), self.at(self.clock.now)
        if game is None:
            found = list(r.changes)
        else:
            f = listed(season, str(game))
            found = [x for x in [f and self._called(r, f)] if x]
        if not found:
            raise Unsupported("that is as it was")
        return {"round": r.id, "games": found}

    def _called(self, r: Round, f) -> str | None:
        """The name a game was changed under, which may be another one than it has now."""
        season = self.at(r.now)
        return next((g for g in r.changes if (x := listed(season, g)) and x.id == f.id), None)

    def _played(self, place: Place, r: Round, noons: Iterable[datetime]) -> tuple[datetime, str]:
        """The first noon at which it is known how a team's next game went, or that it was not
        played. It goes there a noon at a time, and looks at nothing after the one it stops at."""
        games = ahead(self.at(r.now), r.team)
        if not games:
            raise Unsupported("no game of theirs is on the schedule yet. Go on by a day or a week")
        game, clock = games[0], Clock(r.now)
        records = Timed(place.open(), clock, place.unset)
        for at in noons:
            clock.now = min(at, place.end)
            f = listed(records.read(clock.now).season, game.id)
            if f is None or f.status in ("postponed", "canceled"):
                return clock.now, "put off"
            if f.status == "settled":
                return clock.now, "played"
            if f.starts is None or f.starts > max(game.starts + timedelta(hours=12), clock.now):
                return clock.now, "put off"
            if clock.now >= min(game.starts + SILENT, place.end):
                return clock.now, "no word"
        raise Unsupported("it is not known when their next game is played")

    def _rewind(self, to=None) -> dict:
        r = self._on()
        at = instant(to) if to is not None else max((x for x in r.stops if x < r.now), default=None)
        if at is None or at not in r.stops or at >= r.now:
            raise ValueError("the clock goes back to a moment it stood at before")
        return {"round": r.id, "at": stamp(at)}

    def _reset(self) -> dict:
        """Another go from the same day. What was answered before stays with the round before."""
        r = self._on()
        first = [{k: v for k, v in a.items() if k not in ("id", "at")} for a in r.asks
                 if instant(a["at"]) == r.opening]  # fmt: skip
        return {"do": "begin", "round": len(self.rounds) + 1, "place": list(r.place),
                "at": stamp(r.opening), "again": r.id,
                **({"asks": first} if r.week else {})}  # fmt: skip

    def _leave(self) -> dict:
        return {"round": self._on(False).id}

    def _warm(self) -> None:
        """Begins the forecast that is asked for next, while somebody thinks of their own."""
        r = self.round
        if not self._warms or r is None:
            return
        s = self.select()

        def work():
            with self._warming:  # One at a time, and only what is still to be asked for.
                if self.clock.now != s.cutoff:
                    return
                try:
                    self._known(self.place(s), s.cutoff, s.draws, s.seed)
                except Exception:  # noqa: S110  Whoever asks for it is told why.
                    pass

        threading.Thread(target=work, daemon=True).start()


def _bare(told):
    """An answer without where the records stand, since those go on past the clock."""
    if isinstance(told, dict):
        return {k: None if k == "watermarks" else _bare(v) for k, v in told.items()}
    return [_bare(x) for x in told] if isinstance(told, list) else told


# The views.


def _shell(app: "Traveller", s: Selection) -> dict:
    """What a page needs around it, from what was known, without playing the season out."""
    from .views import frame

    season = app.at(s.cutoff)
    asked = [q["what"] for q in questions(season.competition)]
    return frame(app, s, season) | {"questions": asked, "travels": True}


def travel(app: Application, s: Selection) -> dict:
    """The clock, the round that is on and what was known then. No forecast is in it."""
    if not isinstance(app, Traveller):
        raise Unsupported("no season is being travelled here")
    r, made = app.round, app.rounds
    place = app.place(app.select())
    rules = place.records.competition
    season = app.at(app.clock.now)
    body = {
        "clock": {"now": stamp(app.clock.now), "zone": rules.zone,
                  "over": r is not None and r.now >= app.whole[r.place].end},
        "places": [{"sport": p.sport, "competition": p.competition, "title": p.title,
                    "start": stamp(p.start), "days": openings(p)} for p in app.whole.values()],
        "step": r.step if r else "begin", "after": len(app.journal.steps),
        "cut": app.journal.cut,
        "questions": questions(rules), "draws": rules.draws, "round": None, "facts": None, "picks": None, "checks": None,
        "table": None,
        "provenance": provenance(place, season), "warnings": warnings(season),
        "played": returns(made), "open": None, "people": app.people, "most": party.MOST,
    }  # fmt: skip
    if r is None:
        return body
    body["round"] = {
        "id": r.id, "opening": stamp(r.opening), "now": stamp(r.now), "again": r.again,
        "team": r.team, "what": r.what, "remembers": r.remembers,
        "stops": [stamp(x) for x in r.stops], "answers": r.told, "moves": r.moves,
        "players": r.players, "waiting": r.waiting,
        "open": r.open and stamp(r.open), "locked": r.locked, "week": r.week,
        "before": [{"id": x.id, "answers": x.told} for x in made
                   if x.id != r.id and (x.place, x.team, x.what) == (r.place, r.team, r.what)],
    }  # fmt: skip
    if r.team is None:
        if rules.ranking is None:  # Where most are out soon, and each round settles a question.
            body["open"] = {t: held for t in rules.ids if (held := [
                q["what"] for q in body["questions"] if came_about(season, t, q["what"]) == OPEN])}  # fmt: skip
        return body | {"picks": picks(season), "table": table(season)}
    last = max((x for x in r.stops if x < r.now), default=None)
    since = [] if last is None else [
        w for w in place.records.results(app.at(last), season) if r.team in w.fixture.sides]  # fmt: skip
    over = [f for f in season.fixtures if f.status == "settled" and r.team in f.sides]
    over.sort(key=lambda f: (f.starts, f.id))
    soon = ahead(season, r.team, DAYS)
    body["facts"] = {
        "table": table(season), "last": [f.id for f in over[-5:]],
        "next": [f.id for f in (soon if len(soon) >= 3 else ahead(season, r.team)[:3])],
        "since": None if last is None else {"from": stamp(last), "games": [
            {"id": w.fixture.id, "at": stamp(w.at),
             "won": None if w.fixture.result is None else
             w.fixture.result.winner * (1 if w.fixture.home == r.team else -1)} for w in since]},
    }  # fmt: skip
    now = lambda id: f.id if (f := listed(season, id)) else id  # noqa: E731
    body["checks"] = [
        c | {"games": [now(id) for id in c["games"]],
             "stands": standing(c, season) if instant(c["at"]) <= r.now else "open",
             "settled": settled(c, place.records, app.at(instant(c["at"])), season)
             if instant(c["at"]) < r.now else None}
        for c in r.checks
    ]  # fmt: skip
    # What is not over yet by the clock is not told, also where somebody went back.
    put = {f.id: told for id, told in r.changes.items()
           if (f := listed(season, id)) and f.status == "settled"}  # fmt: skip
    return body | {"challenge": _challenge(place, r, season, now), "changes": put}


def answered(r: Round, until: datetime, who: str | None = None) -> list[tuple[dict, list[dict]]]:
    """Each thing a round asked up to a moment, the question itself first, and every answer to it
    that somebody gave and that can be told."""
    main = {"id": "main", "at": stamp(r.opening), "rule": "main", "kind": "season",
            "team": r.team, "what": r.what, "games": []}  # fmt: skip
    said = [a | {"ask": "main", "passed": a["skipped"]} for a in r.answers] + r.said
    said = [s for s in said if s["player"] == who and not r.sealed(s)]
    return [(a, [s for s in said if s["ask"] == a["id"] and instant(s["at"]) <= until])
            for a in (main, *r.asks) if instant(a["at"]) <= until]  # fmt: skip


def _challenge(place: Place, r: Round, season, now: Callable) -> dict:
    """What else was asked, what was answered and what came of it, by the clock. The question
    itself is the first of them. No forecast is in it, and nothing that is not to be told yet."""
    rows, firsts, people = [], [], r.players or [None]
    told = {p: answered(r, r.now, p) for p in people}
    for k, (a, _) in enumerate(told[people[0]]):
        mine = {p: told[p][k][1] for p in people}
        first = {p: next((s for s in said if not s["passed"]), None) for p, said in mine.items()}
        stands = challenge.stands(a, season)
        over = stands in (YES, NO)
        when = None
        if a["kind"] == "games" and over:
            then = place.records.read(instant(a["at"])).season
            when = settled(a, place.records, then, season)
        by = {p: {"mark": r.marks.get((a["id"], p)) if over else None,
                  "score": challenge.score(first[p], stands == YES) if first[p] and over else None}
              for p in people}  # fmt: skip
        firsts.append({"ask": a, "stands": stands, "first": first})
        rows.append({
            "id": a["id"], "ask": a | {"games": [now(id) for id in a["games"]]},
            "said": sorted((s for said in mine.values() for s in said), key=lambda s: s["n"]),
            "pending": a in r.pending, "stands": stands, "settled": when,
            **(by[None] if not r.players else {"by": by}),
        })  # fmt: skip
    tallies = {p: challenge.tally({"ask": x["ask"], "stands": x["stands"], "said": x["first"][p]}
                                  for x in firsts) for p in people}  # fmt: skip
    body = {"rows": rows, "bases": challenge.BASES, "rules": challenge.RULES}
    if not r.players:
        return body | {"tally": tallies[None]}
    return body | {"tallies": tallies, "party": party.compare(firsts, r.players)}


def openings(place: Place) -> list[str]:
    """Days to begin on: every seventh, or closer together in a short season.

    They go by the schedule as it was before the season began, so they say
    nothing of how long it went on after that. The last day of a draw is set
    beforehand, and then every day between will do.
    """
    clock = Clock(place.start)
    season = Timed(place.open(), clock, place.unset).read(clock.now).season
    zone = ZoneInfo(season.competition.zone)
    days = sorted(season.day(f) for f in season.regular if f.starts is not None)
    if not days and season.competition.ranking is None:
        days = [t.astimezone(zone).date() for t in (place.start, place.end)]
    if not days:
        return []
    span = (days[-1] - days[0]).days
    step = 7 if span >= 56 else max(1, span // 8)
    day = days[0] + timedelta(days=2 * step)
    if step == 7:
        day += timedelta(days=(6 - day.weekday()) % 7)
    found = []
    while day <= days[-1]:
        if place.start <= _noon(day, zone) < place.end:
            found.append(day.isoformat())
        day += timedelta(days=step)
    return found


def table(season) -> list[dict]:
    """Where every team stands, by what was known, in the order the rules give where there is one."""
    rows, rules = season.table(), season.competition
    try:
        made = season.standings()
    except Unsupported:
        told = {t: [row.won, row.drew, row.lost] for t, row in rows.items()}
        if rules.ranking is None:  # A draw's matches go into no table.
            told = {t: [0, 0, 0] for t in rows}
            for f in season.fixtures:
                if f.result is not None:
                    for t, won in ((f.home, f.result.winner), (f.away, -f.result.winner)):
                        told[t][1 - won] += 1
        order = sorted(told, key=lambda t: (told[t][2] - told[t][0], rules.ids.index(t)))
        return [{"group": None, "place": None, "team": t, "won": told[t][0], "drew": told[t][1],
                 "lost": told[t][2], "points": None} for t in order]  # fmt: skip
    found = []
    for group, order in made.orders.items():
        at = 1
        for held in order:
            for t in held:
                found.append({
                    "group": group if len(made.orders) > 1 else None, "place": at, "team": t,
                    "won": rows[t].won, "drew": rows[t].drew, "lost": rows[t].lost,
                    "points": None if made.points is None else made.points[t],
                })  # fmt: skip
            at += len(held)
    return found


def provenance(place: Place, season) -> dict:
    """Where the schedule and the results are from, and what that leaves out."""
    modes = {x.mode == "historical" for x in place.records.sources}
    mode = "recorded" if modes == {False} else "archive" if modes == {True} else "both"
    says = []
    if mode == "recorded":
        says = ["Every date, result and correction stands as it arrived, and from when it arrived"]
    elif mode == "both":
        day = place.start.astimezone(ZoneInfo(place.records.competition.zone))
        says = [
            f"From {day:%B %-d, %Y} on, every date, result and correction stands as it arrived, and "
            "from when it arrived. A game whose result had not arrived is not known to be over, and "
            "no forecast is made around it",
            "What was before that is from an archive, with the dates and the results as they were "
            "told last",
        ]  # fmt: skip
    else:
        says = [
            "Each result counts as known twelve hours after its game began. When it could first "
            "be read is not on file",
            "The dates are the ones the games were played on in the end. A game that was moved "
            "stands on its later date from the first, and the files do not say which were",
            "The files hold only what was told last. A result that was corrected is not shown as "
            "it was before",
        ]  # fmt: skip
    if place.unset is not None:
        says.append("Each team's last two games are set in December, by the cup. The files do "
                    "not say when, so each is kept back until it begins")  # fmt: skip
    return {"mode": mode, "says": [*says, *place.told], "title": place.title}


def warnings(season) -> list[str]:
    """What is missing from a forecast of a season as it was known."""
    audit, found = season.audit(), []
    if audit.short:
        n, most = sum(audit.short.values()), max(audit.short.values())
        found.append(
            f"The schedule is not complete: {len(audit.short)} teams are owed up to {most} games "
            f"that nobody lists yet, {n} places in all. The forecast leaves them out, so the "
            "records in it are short"
        )
    if audit.postponed:
        n = len(audit.postponed)
        found.append(f"{n} {'game is' if n == 1 else 'games are'} put off. The forecast has them "
                     "played before the season ends")  # fmt: skip
    return found


def reveal(app: Application, s: Selection) -> dict:
    """What the season played out says of the question, at every moment an answer was given of,
    and what a check would have done to it. With something put in, what that does as well."""
    if not isinstance(app, Traveller):
        raise Unsupported("no season is being travelled here")
    r = app._on()
    base = {"sport": s.sport, "competition": s.competition, "draws": s.draws, "seed": s.seed}
    askers: dict[str, tuple] = {}

    def asker(at: str, **more):
        key = at + canonical(more)
        if key not in askers:
            chosen = app.select({**base, "cutoff": at, **more})
            world = app.world(chosen)
            if world.refused:
                raise Unsupported(_counted(world.refused))
            askers[key] = _Asker(world.future), world
        return askers[key]

    def figure(at: str, **more) -> dict:
        try:
            made, world = asker(at, **more)
            told = made("chance", made.outcome(r.team, r.what))
        except Unsupported as why:
            return {"at": at, "refused": str(why)}
        return {"at": at, "simulation": world.future.id, "draws": s.draws,
                **{k: told[k] for k in ("value", "error", "with", "seasons")},
                "assumes": list(world.future.plan.assumptions)}  # fmt: skip

    open_ = [x for x in sorted({r.opening, *(instant(a["at"]) for a in r.answers)})
             if x <= r.now and x <= r.open]  # fmt: skip
    stops = [figure(stamp(x)) for x in open_]
    checks = []
    for c in r.checks:
        if instant(c["at"]) > r.now:
            continue
        checks.append({"n": c["n"], "at": c["at"], **_split(asker, r, c)})
    foretold = []
    for a in r.asks:
        if instant(a["at"]) <= r.now:
            then = [x for x in open_ if x >= instant(a["at"])]
            told = [_foretold(asker, app.at(x), a, x) for x in then]
            foretold.append({"id": a["id"], "stops": [x for x in told if x is not None]})
    here = app.at(r.now)
    offers = [{"games": n, "least": k, "ids": [f.id for f in ahead(here, r.team)[:n]]}
              for n, k in ((1, 1), (2, 2), (3, 3), (3, 2)) if len(ahead(here, r.team)) >= n]  # fmt: skip
    other = None
    if s.scenario or s.turned:
        other = figure(stamp(s.cutoff), scenario=s.scenario.to_dict(),
                       turned=s.turned and s.turned.to_dict())  # fmt: skip
        other["was"] = figure(stamp(s.cutoff))
    return {"team": r.team, "what": r.what, "stops": stops, "checks": checks, "offers": offers,
            "challenge": foretold, "other": other}  # fmt: skip


def _foretold(asker: Callable, season, ask: Mapping, at: datetime) -> dict | None:
    """The forecast's chance of something that was asked, as it was at a moment. None where it was
    settled by then. Of some games it is the chance that the ones left do what is still needed."""
    at = stamp(at)
    if challenge.stands(ask, season) != OPEN:
        return None
    if ask["kind"] == "games":
        held = [listed(season, id) for id in ask["games"]]
        won = sum(f.result.winner == (1 if f.home == ask["team"] else -1)
                  for f in held if f and f.result)  # fmt: skip
        ask = {"kind": "games", "team": ask["team"], "least": ask["least"] - won,
               "games": [f.id for f in held if f and f.remaining]}  # fmt: skip
    try:
        made, _ = asker(at)
        words = made.outcome(ask["team"], ask["what"]) if ask["kind"] == "season" else (
            happens(made, ask))  # fmt: skip
        told = made("chance", words)
    except Unsupported as why:
        return {"at": at, "refused": str(why)}
    return {"at": at, "value": told["value"], "error": told["error"]}


def _counted(why: str, most: int = 3) -> str:
    """A reason given game by game, told by how many games it is of where there are many."""
    parts = [x.partition(": ") for x in why.split("; ")]
    if len(parts) <= most or not all(x[1] for x in parts):
        return why
    return "; ".join(f"each of {n} games: {x}" if n > 1 else x
                     for x, n in Counter(x[2] for x in parts).items())  # fmt: skip


def happens(asker: _Asker, check: Mapping) -> str:
    """The words of a check, of the very games it was made of."""
    games = [f"beats({asker.called(check['team'])}, {json.dumps(id)})" for id in check["games"]]
    ways = [" and ".join(x) for x in combinations(games, check["least"])]
    return ways[0] if len(ways) == 1 else " or ".join(f"({w})" for w in ways)


def _split(asker: Callable, r: Round, check: Mapping) -> dict:
    """The question's chance at the moment of a check, with the check and without it."""
    try:
        made, _ = asker(check["at"])
        thing, words = made.outcome(r.team, r.what), happens(made, check)
        found = {"chance": made("chance", words)}
    except Unsupported as why:
        return {"refused": str(why)}
    for key, given in (("with", f"({words})"), ("without", f"not ({words})")):
        try:
            found[key] = made("chance", thing, given)
        except (Unsupported, ValueError) as why:
            found[key] = {"refused": str(why)}
    return found


__all__ = [
    "Ahead", "Clock", "Journal", "Round", "Timed", "Traveller", "ahead", "clocked", "happens",
    "listed", "openings", "picks", "provenance", "questions", "returns", "reveal", "rounds", "settled",
    "standing", "table", "travel", "warnings",
]  # fmt: skip
