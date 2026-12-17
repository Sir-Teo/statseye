"""Research held to an order: what is asked is fixed, then forecast, and only then looked up.

    data = Dataset.build("rest", view, units, [home_share, rest], archives=[manifest])
    register = Register("studies/rest")
    register.seal(Plan("rest", ..., dataset=data.id, endpoints=...), data, published=commit)
    register.enter("rest", candidate, forecasts)         # every unit, or why not
    register.enter("rest", reference, forecasts)
    result = register.open("rest", view, decision=decision)
    admission(register, "rest", data, case=case)         # what stands in the way of using it

A feature can read only what had been received by its unit's cutoff, and
every value says which records it rests on or why there is none. A
study's outcomes are opened once, after its plan was sealed and all its
forecasts were entered, and what was asked cannot be changed after.

Studies of real games are closed. ``EARLIEST`` is the first day the E1
review allows, and even then a person has to write a ``Decision`` that
names the study. Nothing here fits a model, and nothing puts one to use:
an admission is a statement about evidence and changes no provider. See
research/decisions.md.

    python -m statseye.engine.study demo FOLDER          # the whole way, on invented games
"""

import argparse
import json
import math
import textwrap
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from inspect import getsource
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ..core import Fact, Scope, canonical, digest, identifier, instant, parse_json, stamp
from .benchmark import Case, Row, audit, verdict
from .chain import Chain, read
from .future import Unsupported
from .manifest import Manifest

EARLIEST = datetime(2027, 4, 12, tzinfo=UTC)
"""Before this no outcome of a real game is opened, whatever is decided."""
PERIODS = {
    "day": lambda t: t.date().isoformat(),
    "week": lambda t: "{}-W{:02}".format(*t.isocalendar()[:2]),
    "month": lambda t: f"{t:%Y-%m}",
}
"""What may count as one independent observation. All in UTC."""
SCORES = {
    "brier": lambda p, y: (p - y) ** 2,
    "log": lambda p, y: -math.log(p if y else 1 - p) if 0 < (p if y else 1 - p) else math.inf,
}


# What is known of each unit.


class Unit(NamedTuple):
    """One game to be forecast, and the time by which everything used must have arrived."""

    event: str
    cutoff: datetime


@dataclass(frozen=True)
class Missing:
    """A feature that has no value here, and why."""

    why: str


@dataclass(frozen=True)
class Feature:
    """One thing worked out for each unit from records that had arrived by its cutoff."""

    name: str
    says: str
    """What it is, in words."""
    reads: tuple[str, ...]
    """The kinds of record it may read."""
    make: Callable
    """Called with a ``Reader`` and the event. Gives a plain value or ``Missing``."""

    def __post_init__(self):
        identifier(self.name)
        if not self.says or not self.reads:
            raise ValueError(f"say what {self.name} is, and which kinds of record it reads")
        self.held()

    def held(self) -> dict:
        """The plain values its function was made with. Anything else could hide another source."""
        made = self.make
        cells = [c.cell_contents for c in getattr(made, "__closure__", None) or ()]
        kept = [*cells, *(made.__defaults__ or ()), *(made.__kwdefaults__ or {}).values()]
        try:
            return {"held": parse_json(canonical(kept))}
        except (TypeError, ValueError):
            raise ValueError(f"{self.name} holds more than plain values, so what it reads is not "
                             "only what it is given") from None  # fmt: skip

    def to_dict(self) -> dict:
        code = digest(textwrap.dedent(getsource(self.make)))
        return {"name": self.name, "says": self.says, "reads": list(self.reads), "code": code,
                **self.held()}  # fmt: skip


class Reader:
    """All that one feature may look at for one unit, with a note of what it looked at."""

    def __init__(self, held: Mapping[str, tuple[Fact, ...]], cutoff: datetime, reads, sides):
        self._held, self.cutoff, self._reads, self._sides = held, cutoff, reads, sides
        self.used: dict[tuple, Fact] = {}

    def facts(self, kind: str, *, event: str | None = None, team: str | None = None):
        """The records of a kind as they stood at the cutoff, of one event or with one side."""
        if kind not in self._reads:
            raise ValueError(f"it says it reads {', '.join(self._reads)}, and reads {kind}")
        found = tuple(
            f for f in self._held.get(kind, ())
            if event in (None, f.event_id) and (team is None or team in self._sides(f))
        )  # fmt: skip
        self.used.update({(*f.key, f.revision): f for f in found})
        return found


class Cell(NamedTuple):
    """One feature of one unit, and what it rests on."""

    value: float | int | str | bool | None
    why: str
    """Why there is none, where there is none."""
    records: int
    latest: datetime | None
    """When the last of the records it rests on became available."""
    rests_on: str
    """A digest of those records, versions and all."""


@dataclass(frozen=True)
class Dataset:
    """Features of every unit, with no outcomes. Its ID covers all that went into it."""

    name: str
    units: tuple[Unit, ...]
    features: tuple[Feature, ...]
    rows: tuple[tuple[Cell, ...], ...]
    starts: tuple[datetime, ...]
    """When each game was to begin, as was known at its cutoff."""
    sides: tuple[tuple[str, str], ...]
    origin: Mapping
    """The ledger's scope and watermark, the archives behind it and whether it is made up."""

    @classmethod
    def build(
        cls, name: str, view, units: Iterable[Unit], features: Iterable[Feature], *,
        archives: Iterable[Manifest] = (),
    ) -> "Dataset":  # fmt: skip
        units = tuple(sorted((Unit(e, instant(t)) for e, t in units), key=lambda u: (u[1], u[0])))
        features = tuple(features)
        if not units or not features:
            raise ValueError("a dataset has units and features")
        for what, names in (("units", [u.event for u in units]), ("features", [f.name for f in features])):  # fmt: skip
            if len(set(names)) != len(names):
                raise ValueError(f"two {what} have the same name")
        kinds = {"schedule", *(k for f in features for k in f.reads)}
        rows, starts, sides, at = [], [], [], None
        known = _Known(view, kinds, units[-1].cutoff)
        for unit in units:
            if unit.cutoff != at:
                at = unit.cutoff
                held = known.at(at)
            told = next((f.data for f in held["schedule"] if f.event_id == unit.event), None)
            if told is None:
                raise ValueError(f"{unit.event} was not on the schedule at {stamp(at)}")
            begins = instant(told["starts_at"])
            if not at < begins:
                raise ValueError(f"the cutoff of {unit.event} is not before its start")
            starts.append(begins)
            sides.append(tuple(told["participants"]))
            rows.append(
                tuple(_cell(f, unit, Reader(held, at, f.reads, known.sides)) for f in features)
            )
        origin = {
            "scope": view.scope.key,
            "mode": view.mode,
            "watermark": view.watermark,
            "made_up": _made_up(view),
            "archives": {m.name: m.id for m in archives},
        }
        return cls(name, units, features, tuple(rows), tuple(starts), tuple(sides), origin)

    @property
    def id(self) -> str:
        return digest(canonical(self.to_dict()))

    @property
    def made_up(self) -> bool:
        return self.origin["made_up"]

    def missing(self) -> dict[str, dict[str, int]]:
        """For each feature, how many units have none and for what reasons."""
        found = {}
        for n, f in enumerate(self.features):
            whys = [row[n].why for row in self.rows if row[n].value is None]
            found[f.name] = {why: whys.count(why) for why in sorted(set(whys))}
        return found

    def late(self) -> list[str]:
        """Every value resting on a record that came after its unit's cutoff. Best empty."""
        return [
            f"{f.name} of {u.event}"
            for u, row in zip(self.units, self.rows, strict=True)
            for f, cell in zip(self.features, row, strict=True)
            if cell.latest is not None and cell.latest > u.cutoff
        ]

    def again(self, view) -> list[str]:
        """Every value that comes out another way from the records now. Best empty."""
        now = Dataset.build(self.name, view, self.units, self.features)
        return [
            f"{f.name} of {u.event}"
            for u, one, two in zip(self.units, self.rows, now.rows, strict=True)
            for f, a, b in zip(self.features, one, two, strict=True)
            if a != b
        ]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "origin": dict(self.origin),
            "features": [f.to_dict() for f in self.features],
            "units": [
                {
                    "event": u.event, "cutoff": stamp(u.cutoff), "starts": stamp(starts),
                    "sides": list(sides),
                    "cells": [[c.value, c.why, c.records, c.latest and stamp(c.latest), c.rests_on]
                              for c in row],
                }
                for u, starts, sides, row in zip(
                    self.units, self.starts, self.sides, self.rows, strict=True
                )
            ],
        }  # fmt: skip


def _cell(feature: Feature, unit: Unit, reader: Reader) -> Cell:
    found = feature.make(reader, unit.event)
    why = ""
    if isinstance(found, Missing):
        found, why = None, identifier(found.why)
    elif (
        type(found) not in (int, float, str, bool)
        or found != found
        or found in (math.inf, -math.inf)
    ):
        raise ValueError(
            f"{feature.name} of {unit.event} is {found!r}. A feature gives a plain value, or "
            "Missing with the reason"
        )
    used = sorted(reader.used.items())
    latest = max((f.available_at for _, f in used), default=None)
    return Cell(found, why, len(used), latest, digest(canonical([list(k) for k, _ in used])))


class _Known:
    """What a view holds at one cutoff after another, as ``view.at`` gives it, read only once."""

    def __init__(self, view, kinds, until: datetime):
        self._come = {k: list(view.changes(until, kind=k)) for k in sorted(kinds)}
        self._next = dict.fromkeys(self._come, 0)
        self._now: dict[str, dict] = {k: {} for k in self._come}
        self._names: dict[tuple, tuple] = {}

    def at(self, cutoff: datetime) -> dict[str, tuple[Fact, ...]]:
        for kind, come in self._come.items():
            n, now = self._next[kind], self._now[kind]
            while n < len(come) and come[n].available_at <= cutoff:
                now[come[n].key] = come[n]
                n += 1
            self._next[kind] = n
        return {
            k: tuple(f for _, f in sorted(now.items()) if not f.withdrawn)
            for k, now in self._now.items()
        }

    def sides(self, fact: Fact) -> tuple:
        key = *fact.key, fact.revision
        if key not in self._names:
            told = fact.data
            self._names[key] = tuple(told.get("participants") or told.get("score") or ())
        return self._names[key]


def _made_up(view) -> bool:
    """Whether everything in a ledger was put there as simulated, by its writers' own account."""
    batches = [b for b in view.ledger.batches() if b["watermark"] <= view.watermark]
    return bool(batches) and all(b["provenance"].get("simulated") is True for b in batches)


# What is asked, and who answers.


@dataclass(frozen=True)
class Endpoint:
    """One comparison: that a candidate's mean score is lower than a reference's."""

    name: str
    candidate: str
    against: str
    score: str = "brier"
    margin: float = 0.0
    """By how much at the least. The whole interval must lie beyond it."""

    def __post_init__(self):
        if self.score not in SCORES or self.candidate == self.against or not 0 <= self.margin < 1:
            raise ValueError(f"an endpoint compares two entries by {' or '.join(SCORES)}")


@dataclass(frozen=True)
class Plan:
    """Everything a study will do with its outcomes, fixed before any is seen."""

    name: str
    question: str
    dataset: str
    """The ID of the dataset whose units are forecast: did the first side win?"""
    endpoints: tuple[Endpoint, ...]
    left_out: str
    """Which units have no outcome, and what is done with them."""
    not_shown: str
    """What a good result would not show."""
    apart: str = "week"
    """What counts as one independent observation."""
    clusters: int = 16
    """The fewest of them that say anything."""
    units: int = 400
    share: float = 0.6
    """The share of them in which the candidate must be the better."""
    alpha: float = 0.05
    """The chance of a false success, over all the endpoints together."""

    def __post_init__(self):
        identifier(self.name)
        object.__setattr__(self, "endpoints", tuple(self.endpoints))
        if not all((self.question, self.left_out, self.not_shown)):
            raise ValueError("say what is asked, what is left out and what it would not show")
        if not self.endpoints or len({e.name for e in self.endpoints}) != len(self.endpoints):
            raise ValueError("a plan has endpoints, each with a name of its own")
        if self.apart not in PERIODS or not 0 < self.alpha < 0.5 or not 0 <= self.share <= 1:
            raise ValueError(
                f"apart is one of {', '.join(PERIODS)}, and alpha and share are shares"
            )
        if type(self.clusters) is not int or type(self.units) is not int or self.clusters < 2:
            raise ValueError("it takes two independent observations to know how far they differ")

    @property
    def level(self) -> float:
        """The level of each endpoint's interval, so that all of them together keep ``alpha``."""
        return 1 - self.alpha / len(self.endpoints)

    @property
    def entries(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(n for e in self.endpoints for n in (e.candidate, e.against)))

    def to_dict(self) -> dict:
        return parse_json(canonical(asdict(self)))

    @classmethod
    def read(cls, body: Mapping) -> "Plan":
        return cls(**{**body, "endpoints": tuple(Endpoint(**e) for e in body["endpoints"])})

    @property
    def id(self) -> str:
        return digest(canonical(self.to_dict()))


@dataclass(frozen=True)
class Entry:
    """Who gives some forecasts, and what was fixed before they were given."""

    name: str
    made_by: str
    """What it is, in words."""
    version: str
    """A digest or a commit of its code and its parameters."""
    learned_until: datetime | None = None
    """The last moment of anything it was fitted to. None where nothing was fitted."""

    def __post_init__(self):
        for name in ("name", "made_by", "version"):
            identifier(getattr(self, name))
        if self.learned_until is not None:
            object.__setattr__(self, "learned_until", instant(self.learned_until))


@dataclass(frozen=True)
class Decision:
    """A person's decision about one study, read from a file. Nothing in this package writes one."""

    by: str
    given: datetime
    allows: str
    """``open`` its outcomes, or ``admit`` its candidate."""
    about: str
    """The ID of the plan, or of the result."""
    why: str

    def __post_init__(self):
        for name in ("by", "about", "why"):
            identifier(getattr(self, name))
        object.__setattr__(self, "given", instant(self.given))
        if self.allows not in ("open", "admit"):
            raise ValueError("a decision allows to open or to admit")

    @classmethod
    def read(cls, path: str | Path) -> "Decision":
        body = parse_json(Path(path).read_text(encoding="utf-8"))
        wanted = {"by", "given", "allows", "about", "why"}
        if not isinstance(body, dict) or set(body) != wanted:
            raise ValueError(f"a decision holds exactly {', '.join(sorted(wanted))}")
        return cls(**body)

    def refuses(self, allows: str, about: str, now: datetime) -> str | None:
        if self.allows != allows or self.about != about:
            return (
                f"the decision is to {self.allows} {self.about[:12]}, not to {allows} {about[:12]}"
            )
        return f"the decision is dated {stamp(self.given)}" if now < self.given else None


# What came of it.


class Compared(NamedTuple):
    """One endpoint: the mean of the candidate's score less the reference's. Below 0 is better."""

    endpoint: str
    difference: float
    low: float
    high: float
    level: float
    units: int
    clusters: int
    better: float
    """The share of clusters in which the candidate's was lower."""
    candidate: float
    against: float
    """Each one's own mean score."""
    holds: bool
    """Whether everything the plan asked of it came out."""


def compare(one, two, clusters, *, level: float) -> tuple[float, float, float, float]:
    """The mean difference of paired scores, its interval over whole clusters, and how many favor it.

    The interval takes each cluster as one observation, however many
    units it has, and the t distribution for their number.
    """
    from scipy.stats import t

    gap = np.asarray(one, float) - np.asarray(two, float)
    _, which = np.unique(np.asarray(clusters), return_inverse=True)
    many, mean = int(which.max()) + 1, float(gap.mean())
    if many < 2:
        raise ValueError("it takes two clusters to know how far they differ")
    sums = np.bincount(which, gap - mean)
    error = math.sqrt(many / (many - 1) * float((sums**2).sum())) / len(gap)
    reach = float(t.ppf(0.5 + level / 2, many - 1)) * error
    return mean, mean - reach, mean + reach, float((np.bincount(which, gap) < 0).mean())


@dataclass(frozen=True)
class Result:
    """What a study's one look at its outcomes gave. It is never worked out on other terms."""

    body: Mapping

    @property
    def id(self) -> str:
        return digest(canonical(self.body))

    @property
    def verdict(self) -> str:
        """``holds`` if every endpoint does, ``does not hold``, or ``insufficient``."""
        return self.body["verdict"]

    @property
    def endpoints(self) -> tuple[Compared, ...]:
        return tuple(Compared(**e) for e in self.body["endpoints"])

    def __str__(self):
        b = self.body
        lines = [f"{b['plan']}: {self.verdict}" + (", on invented games" if b["made_up"] else "")]
        lines += [f"  {why}" for why in b["thin"]]
        for e in self.endpoints:
            lines.append(
                f"  {e.endpoint}: {e.candidate:.4f} against {e.against:.4f}, "
                f"{e.difference:+.4f} ({e.low:+.4f} to {e.high:+.4f} at {e.level:.1%}), "
                f"better in {e.better:.0%} of {e.clusters}"
            )
        lines += [f"  {n} units have no outcome: {why}" for why, n in b["void"].items()]
        return "\n".join(lines)


class Register:
    """A folder of studies: a log of what was fixed, entered, opened and found, in that order.

    ``clock`` gives the time of every step. The steps of one study can
    only be taken in their order, and none of them twice.
    """

    def __init__(self, folder: str | Path, *, clock: Callable[[], datetime] | None = None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = Chain(self.folder / "register.jsonl")
        self.clock = clock or (lambda: datetime.now(UTC))

    def _steps(self, name: str, step: str | None = None) -> list[dict]:
        return [x for x in self.log.lines if x["study"] == name and step in (None, x["step"])]

    def _add(self, name: str, step: str, body: Mapping) -> dict:
        now = self.clock()
        if self.log.lines and now < instant(self.log.lines[-1]["at"]):
            raise ValueError("the clock is behind the last step on record")
        return self.log.add({"study": name, "step": step, "at": stamp(now), **body})

    def _sealed(self, name: str) -> dict:
        found = self._steps(name, "sealed")
        if not found:
            raise Unsupported(f"no plan called {name!r} was sealed")
        return found[0]

    def plan(self, name: str) -> Plan:
        return Plan.read(self._sealed(name)["plan"])

    # The steps.

    def seal(self, plan: Plan, data: Dataset, *, published: str | None = None) -> str:
        """Fix a plan for good. For real games it must have been published, and ``published`` is
        the commit that did. A changed plan is another study, with another name."""
        if self._steps(plan.name):
            raise ValueError(f"{plan.name!r} was sealed. A changed plan needs a name of its own")
        if plan.dataset != data.id:
            raise ValueError("the plan names another dataset")
        if data.late():
            raise ValueError(f"the dataset knows the future: {data.late()[0]}")
        if not data.made_up and not _commit(published):
            raise Unsupported(
                "a plan for real games is published before it is sealed. Give the commit, in full"
            )
        weeks = {PERIODS[plan.apart](t) for t in data.starts}
        if len(data.units) < plan.units or len(weeks) < plan.clusters:
            raise Unsupported(
                f"{len(data.units)} units in {len(weeks)} of a {plan.apart} can never reach the "
                f"{plan.units} in {plan.clusters} that the plan asks for"
            )
        units = [[u.event, stamp(u.cutoff), stamp(s), list(x)]
                 for u, s, x in zip(data.units, data.starts, data.sides, strict=True)]  # fmt: skip
        self._add(plan.name, "sealed", {
            "plan": plan.to_dict(), "id": plan.id, "published": published,
            "made_up": data.made_up, "scope": data.origin["scope"], "units": units,
        })  # fmt: skip
        return plan.id

    def enter(self, name: str, entry: Entry, forecasts: Mapping[str, float]) -> str:
        """Fix one entry's chance that the first side wins, for every unit and no other."""
        sealed, plan = self._sealed(name), self.plan(name)
        if self._steps(name, "opened"):
            raise Unsupported("its outcomes were opened. Nothing can be entered any more")
        if entry.name not in plan.entries:
            raise ValueError(f"the plan compares {', '.join(plan.entries)}, not {entry.name}")
        if any(x["entry"]["name"] == entry.name for x in self._steps(name, "entered")):
            raise ValueError(f"{entry.name} was entered, and is not entered again")
        units = {u[0] for u in sealed["units"]}
        if units != set(forecasts):
            odd = sorted(units ^ set(forecasts))
            raise ValueError(f"{len(odd)} units are without a forecast or unknown, as {odd[0]}")
        for unit, p in forecasts.items():
            if type(p) not in (int, float) or not 0 <= p <= 1:
                raise ValueError(f"the forecast of {unit} is {p!r}, and no chance")
        first = min(instant(u[1]) for u in sealed["units"])
        if entry.learned_until is not None and entry.learned_until > first:
            raise ValueError(f"{entry.name} was fitted past the first cutoff, {stamp(first)}")
        body = parse_json(canonical(asdict(entry) | {
            "learned_until": entry.learned_until and stamp(entry.learned_until)
        }))  # fmt: skip
        made = self._add(
            name, "entered", {"entry": body, "forecasts": dict(sorted(forecasts.items()))}
        )
        return made["sum"]

    def open(self, name: str, view, *, decision: Decision | None = None) -> Result:
        """Look the outcomes up, once, and work out what the plan asked. Asked again, the same.

        That they were opened is on record before any is read. Cut short
        there, it is finished from the same records when asked again.
        """
        sealed, plan, now = self._sealed(name), self.plan(name), self.clock()
        if done := self._steps(name, "found"):
            return Result(done[0]["result"])
        entered = {x["entry"]["name"]: x for x in self._steps(name, "entered")}
        if lacking := [n for n in plan.entries if n not in entered]:
            raise Unsupported(f"{', '.join(lacking)} must be entered first")
        if view.scope.key != sealed["scope"]:
            raise ValueError("these are the records of another competition")
        if not sealed["made_up"] or not _made_up(view):
            if now < EARLIEST:
                raise Unsupported(f"outcomes of real games stay closed until {EARLIEST.date()}, "
                                  "the first day of the E1 review")  # fmt: skip
            why = "there is no decision" if decision is None else (
                decision.refuses("open", sealed["id"], now))  # fmt: skip
            if why:
                raise Unsupported(
                    f"outcomes of real games are opened by a person's decision: {why}"
                )
        opened = self._steps(name, "opened")
        if not opened:
            last = max(instant(u[2]) for u in sealed["units"])
            if now <= last:
                # There is one look, and one taken too early would be lost.
                raise Unsupported(f"its last game has not begun. It does at {stamp(last)}")
            opened = [self._add(name, "opened", {
                "watermark": view.watermark, "until": stamp(now),
                "decision": decision and {**asdict(decision), "given": stamp(decision.given)},
                "units": [_name(sealed["scope"], u[0]) for u in sealed["units"]],
            })]  # fmt: skip
        pinned = view.ledger.view(view.scope, mode=view.mode, watermark=opened[0]["watermark"])
        results = {}
        for f in pinned.at(instant(opened[0]["until"]), kind="result"):
            results.setdefault(f.event_id, []).append(f)
        body = _worked_out(plan, sealed, entered, results)
        return Result(self._add(name, "found", {"result": body})["result"])

    def admit(self, name: str, data: Dataset, decision: Decision, *, case: Case | None = None):
        """Put on record that a person admits a candidate, where nothing stands in the way.

        Nothing is switched to it. That is a change of its own.
        """
        told = admission(self, name, data, case=case)
        why = [f"{g.name}: {g.why}" for g in told if not g.passed]
        found = Result(self._steps(name, "found")[0]["result"])
        if refused := decision.refuses("admit", found.id, self.clock()):
            why.append(refused)
        if why:
            raise Unsupported(f"{name} is not admitted. " + "; ".join(why))
        if self._steps(name, "admitted"):
            raise ValueError(f"{name} was admitted")
        return self._add(
            name, "admitted", {"result": found.id, "by": decision.by, "why": decision.why}
        )

    def __str__(self):
        lines = []
        for name in dict.fromkeys(x["study"] for x in self.log.lines):
            lines.append(name)
            for x in self._steps(name):
                about = {"sealed": lambda x: f"plan {x['id'][:12]}, {len(x['units'])} units",
                         "entered": lambda x: x["entry"]["name"],
                         "opened": lambda x: f"records up to {x['watermark']}",
                         "found": lambda x: x["result"]["verdict"],
                         "admitted": lambda x: f"by {x['by']}"}[x["step"]](x)  # fmt: skip
                lines.append(f"  {x['at'][:19]}  {x['step']:<8}  {about}")
        return "\n".join(lines) or "no study was sealed here"


def _name(scope: str, event: str) -> str:
    return canonical([scope, event])


def _commit(text) -> bool:
    return isinstance(text, str) and len(text) == 40 and set(text) <= set("0123456789abcdef")


def _outcome(facts: list[Fact], sides) -> tuple[bool | None, str]:
    """Whether the first side won, or why that is not known."""
    if not facts:
        return None, "no result is on record"
    told = set()
    for f in facts:
        score = f.data.get("score") or {}
        if set(score) != set(sides) or len(sides) != 2:
            return None, "the result has other sides"
        one, two = (score[s] for s in sides)
        if None in (one, two):
            return None, "the result has no score"
        told.add((one > two) - (one < two))
    if len(told) > 1:
        return None, "its sources differ on who won"
    won = told.pop()
    return (None, "nobody won") if won == 0 else (won > 0, "")


def _worked_out(plan: Plan, sealed: Mapping, entered: Mapping, results: Mapping) -> dict:
    void, kept = {}, []
    for event, _, starts, sides in sealed["units"]:
        won, why = _outcome(results.get(event, []), sides)
        if won is None:
            void[why] = void.get(why, 0) + 1
        else:
            kept.append((event, PERIODS[plan.apart](instant(starts)), won))
    clusters = [c for _, c, _ in kept]
    thin = []
    if len(kept) < plan.units:
        thin.append(f"{len(kept)} units have an outcome, and the plan asks for {plan.units}")
    if len(set(clusters)) < plan.clusters:
        thin.append(f"{len(set(clusters))} of a {plan.apart} have one, and the plan asks for "
                    f"{plan.clusters}")  # fmt: skip
    told = []
    for e in plan.endpoints if not thin else ():
        one, two = (
            [SCORES[e.score](entered[n]["forecasts"][u], won) for u, _, won in kept]
            for n in (e.candidate, e.against)
        )
        if not all(map(math.isfinite, [*one, *two])):
            thin.append(f"{e.name}: a chance of 0 came about, and its log score has no end")
            continue
        mean, low, high, better = compare(one, two, clusters, level=plan.level)
        told.append(Compared(
            e.name, mean, low, high, plan.level, len(kept), len(set(clusters)), better,
            float(np.mean(one)), float(np.mean(two)), high < -e.margin and better >= plan.share,
        )._asdict())  # fmt: skip
    holds = "holds" if told and all(e["holds"] for e in told) else "does not hold"
    return parse_json(canonical({
        "plan": plan.name, "plan_id": sealed["id"], "made_up": sealed["made_up"],
        "verdict": "insufficient" if thin else holds, "thin": thin, "endpoints": told,
        "units": len(kept), "void": void, "outcomes": {u: won for u, _, won in kept},
    }))  # fmt: skip


# Whether it may be used.


class Gate(NamedTuple):
    """One condition of admission, and what was found."""

    name: str
    passed: bool
    why: str


def admission(register: Register, name: str, data: Dataset, *, case: Case | None = None):
    """Everything that must hold before a person may admit a study's candidate.

    ``case`` is the candidate's forecasts of the same units in the form
    ``benchmark.audit`` reads, with its intervals, its joint chances and
    its sampled ones. What cannot be judged for want of them has not passed.
    """
    sealed, found = register._sealed(name), register._steps(name, "found")
    if not found:
        raise Unsupported("its outcomes have not been opened, so there is nothing to admit it by")
    plan, result = register.plan(name), Result(found[0]["result"])
    names = {e.candidate for e in plan.endpoints}
    entries = {x["entry"]["name"]: x for x in register._steps(name, "entered")}
    gates = [
        Gate("endpoints", result.verdict == "holds", f"the plan's comparison: {result.verdict}")
    ]
    worst = []
    for who in sorted(names):
        rows = _rows(sealed, plan, result, entries[who])
        told = [f for f in audit(Case("action", rows, (), ())) if f.kind == "probabilities"]
        worst += [f"{who}: {f.why}" for f in told]
    gates.append(
        Gate("calibration", not worst, "; ".join(worst) or "chances come true as often as said")
    )
    late = data.late() if data.id == plan.dataset else ["this is not the plan's dataset"]
    gates.append(
        Gate("time", not late, "; ".join(late[:3]) or "nothing used came after its cutoff")
    )
    seen = _seen(register, name)
    gates.append(Gate("fresh", not seen, f"{len(seen)} units had been opened by an earlier study"
                      if seen else "no study had opened these units"))  # fmt: skip
    gates.append(_coherent(case, sealed, plan, result, entries))
    gates.append(Gate("real", not sealed["made_up"], "invented games are no evidence about real ones"
                      if sealed["made_up"] else "the games were played"))  # fmt: skip
    return tuple(gates)


def _rows(sealed, plan, result, entered) -> tuple[Row, ...]:
    rows = []
    for event, cutoff, starts, sides in sealed["units"]:
        won = result.body["outcomes"].get(event)
        begins, at = instant(starts), instant(cutoff)
        rows.append(Row(
            "the first side wins", event, event, PERIODS[plan.apart](begins), tuple(sides),
            entered["forecasts"][event], won, at, at, begins, begins, event, tuple(sides),
            void="" if won is not None else "it has no outcome",
        ))  # fmt: skip
    return tuple(rows)


def _seen(register: Register, name: str) -> set[str]:
    """Units of a study that another had opened before this one opened them itself."""
    (mine,) = register._steps(name, "opened")
    before = register.log.lines[: register.log.lines.index(mine)]
    return set(mine["units"]) & {u for x in before if x["step"] == "opened" for u in x["units"]}


def _coherent(case, sealed, plan, result, entries) -> Gate:
    what = "coherence"
    if case is None:
        return Gate(what, False, "no intervals or joint chances were given to judge")
    units = {u[0] for u in sealed["units"]}
    if strange := sorted({r.unit for r in case.rows} - units):
        return Gate(what, False, f"the case is of other units, such as {strange[0]}")
    given = [entries[e.candidate]["forecasts"] for e in plan.endpoints]
    for r in case.rows:
        if r.question != "the first side wins" or r.both is not None:
            continue
        if any(f[r.unit] != r.chance for f in given):
            return Gate(what, False, f"the case has another chance for {r.unit} than was entered")
        if r.happened is not None and result.body["outcomes"].get(r.unit) != r.happened:
            return Gate(what, False, f"the case has another outcome for {r.unit} than was found")
    told = audit(case)
    why = "; ".join(f.why for f in told[:3]) or "joint chances and intervals hold together"
    return Gate(what, verdict(told) == "passed", why)


# Invented games.


def invented(*, weeks: int = 30, games: int = 20, seed: int = 5, first: datetime | None = None):
    """A ledger of games whose true chances are known, the units to forecast, and those chances."""
    from ..ledger import Ledger

    rng, teams = np.random.default_rng(seed), [f"team-{n:02}" for n in range(12)]
    strength = dict(zip(teams, rng.normal(0, 0.8, len(teams)).tolist(), strict=True))
    scope = Scope("basketball", "invented", "2030")
    ledger, first = Ledger(":memory:"), first or datetime(2030, 1, 7, 18, tzinfo=UTC)
    said = dict(scope=scope, source="invented", basis="recorded", revision=1)
    facts, units, truth = [], [], {}
    for w in range(weeks):
        for g in range(games):
            id = f"w{w:02}-{g:02}"
            home, away = (teams[i] for i in rng.choice(len(teams), 2, replace=False))
            starts = first + timedelta(weeks=w, days=int(g * 6 // games), hours=g % 3, minutes=g)
            truth[id] = 1 / (1 + math.exp(strength[away] - strength[home] - 0.3))
            by = int(rng.integers(1, 15)) * (1 if rng.random() < truth[id] else -1)
            told = {"participants": [home, away], "starts_at": stamp(starts), "status": "scheduled"}
            facts.append(Fact(event_id=id, kind="schedule", value=told,
                              received_at=first - timedelta(days=9), **said))  # fmt: skip
            facts.append(Fact(event_id=id, kind="result", value={"score": {home: 100 + by, away: 100}},
                              received_at=starts + timedelta(hours=3), **said))  # fmt: skip
            units.append(Unit(id, starts - timedelta(minutes=30)))
    ledger.append(facts, provenance={"writer": "statseye invented games", "simulated": True})
    return ledger.view(scope), units, truth


def wins_before(side: int, least: int = 3) -> Feature:
    """The share of a side's games it won, of those whose result had arrived."""
    which = "first" if side == 0 else "second"

    def make(reader, event):
        (game,) = reader.facts("schedule", event=event)
        team = game.data["participants"][side]
        scores = [f.data["score"] for f in reader.facts("result", team=team)]
        if len(scores) < least:
            return Missing(f"fewer than {least} results had arrived")
        return sum(s[team] == max(s.values()) for s in scores) / len(scores)

    return Feature(f"wins-{which}", f"the share of its games the {which} side won before",
                   ("schedule", "result"), make)  # fmt: skip


def demo(folder: str | Path, *, seed: int = 5) -> tuple[Register, Dataset, Result]:
    """One study the whole way on invented games: the true chances against one chance for all."""
    view, units, truth = invented(seed=seed)
    data = Dataset.build("invented games", view, units, [wins_before(0), wins_before(1)])
    times = iter(datetime(2031, 1, 1, tzinfo=UTC) + timedelta(hours=n) for n in range(9999))
    register = Register(folder, clock=lambda: next(times))
    plan = Plan(
        "truth", "Are the chances that played the games better than 0.57 for every game?",
        data.id, (Endpoint("win", "truth", "flat"),),
        left_out="Games with no winner have no outcome and are counted.",
        not_shown="Anything about real games.",
    )  # fmt: skip
    register.seal(plan, data)
    register.enter("truth", Entry("truth", "the chances that played the games", "invented"), truth)
    register.enter(
        "truth", Entry("flat", "0.57 for the first side", "1"), dict.fromkeys(truth, 0.57)
    )
    return register, data, register.open("truth", view)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m statseye.engine.study", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    parser.add_argument("action", choices=("demo", "show"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.action == "show":
        lines, _ = read(args.folder / "register.jsonl")
        if not lines:
            print("no study was sealed here")
            return 1
        print(Register(args.folder))
        return 0
    if args.folder.exists() and any(args.folder.iterdir()):
        print(f"{args.folder} is not empty")
        return 2
    register, data, result = demo(args.folder)
    print(f"{data.name}: {len(data.units)} units, dataset {data.id[:12]}")
    for name, whys in data.missing().items():
        print(f"  {name}: {sum(whys.values())} missing {json.dumps(whys) if whys else ''}".rstrip())
    print(f"\n{register}\n\n{result}\n\nmay it be used?")
    for g in admission(register, "truth", data):
        print(f"  {'yes' if g.passed else 'no ':<3} {g.name}: {g.why}")
    return 0


__all__ = [
    "Cell", "Compared", "Dataset", "Decision", "EARLIEST", "Endpoint", "Entry", "Feature", "Gate",
    "Missing", "Plan", "Reader", "Register", "Result", "Unit", "admission", "compare", "demo",
    "invented", "wins_before",
]  # fmt: skip

if __name__ == "__main__":
    raise SystemExit(main())
