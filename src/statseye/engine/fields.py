"""Contests of many in the engine: races, and whatever else ends in places.

    from statseye.engine import Engine, Fields, Listing, entrant, field_sport

    SKI = field_sport("alpine-skiing")
    engine.register("world-cup", SKI, [Fields(SKI, races)])
    future = engine.event("world-cup", "r81").forecast("pregame")
    future.probability(entrant("Gus").wins() | entrant("Ann").wins())
    future.probability(entrant("Gus").ahead_of("Ann") & entrant("Gus").top(3))

:mod:`statseye.race` tells how fast everybody is and who may drop out, unchanged. The race is then run many
times, so one question can take in several who take part, and the engine's own questions, replay and scorecard
serve races as they do games. A race is told from the races that were out before it and nothing else, the
settings included.
"""

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .. import race
from .._refit import GROW as GROW
from .._refit import Refits
from ..core import canonical, digest, identifier, instant
from .adapters import _allow, _index, _pick
from .future import Block, Branch, EventKey, Future, Provenance, Unsupported
from .protocols import INTERFACE
from .query import Event, Quantity
from .sports import Checkpoint, Sport

DRAWS = 8_192
"""How often each race is run."""


def field_sport(key: str) -> Sport:
    """A sport whose contests end in places. It has no periods, so all is told before the start."""
    return Sport(identifier(key), "places", draws=False, periods=(), period_code="",
                 clock=False, level=False)  # fmt: skip


class entrant:  # noqa: N801 - read as a word in a question, as ``player`` is
    """One who takes part, by the name used in the races."""

    def __init__(self, name: str):
        self.name = identifier(name)

    @property
    def place(self) -> Quantity:
        """The place at the end from 1. All who drop out share the one after the last who finished."""
        key = ("entrant", self.name, "place")
        return Quantity.column(key, label=f"{self.name} place", family="place")

    @property
    def _out(self):
        return ("entrant", self.name, "out")

    def drops_out(self) -> Event:
        key = self._out
        return Event(f"{self.name} drops out", {key}, lambda c: c[key] == 1, family="dropping out")

    def top(self, places: int) -> Event:
        """To finish in this place or a better one."""
        if type(places) is not int or places < 1:
            raise ValueError("ask for one place or more")
        out, place = self._out, ("entrant", self.name, "place")
        return Event(
            f"{self.name} in the first {places}", {out, place},
            lambda c: (c[place] <= places) & (c[out] == 0), family=f"first {places}",
        )  # fmt: skip

    def wins(self) -> Event:
        found = self.top(1)
        return Event(f"{self.name} wins", found.needs, found.holds, family="win")

    def ahead_of(self, other: "entrant | str") -> Event:
        """To come before another. Of two who both drop out neither does."""
        name = other.name if isinstance(other, entrant) else identifier(other)
        if name == self.name:
            raise ValueError("name another one")
        mine, theirs = (("entrant", n, "place") for n in (self.name, name))
        return Event(f"{self.name} ahead of {name}", {mine, theirs},
                     lambda c: c[mine] < c[theirs], family="ahead")  # fmt: skip

    def __repr__(self):
        return f"entrant({self.name!r})"


@dataclass(frozen=True)
class Listing:
    """One race, over or to come."""

    event: EventKey
    at: datetime
    """When it is forecast. Only races that were out by then are used."""
    entries: Mapping[str, Sequence[str]]
    """All who take part, each with what they share with others, such as ``team:Reds``."""
    places: Mapping[str, float] | None = None
    """A number for each who finished, the lowest first. Who is not in it dropped out."""
    ready: datetime | None = None
    """When the places were out."""
    facts: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    on: str = ""

    def __post_init__(self):
        object.__setattr__(self, "at", instant(self.at))
        for name in self.entries:
            identifier(name)
        if (self.places is None) != (self.ready is None):
            raise ValueError(f"{self.event}: places go with the time they were out")
        if self.places is not None:
            object.__setattr__(self, "ready", instant(self.ready))
            if self.ready <= self.at:
                raise ValueError(f"{self.event}: places are out after the race was forecast")
            if strangers := set(self.places) - set(self.entries):
                raise ValueError(f"{self.event}: {sorted(strangers)} did not take part")
        self.asked()

    def asked(self) -> race.Race:
        return race.Race(str(self.event), self.at.timestamp(), self.event.season,
                         self.entries, self.facts, self.on)  # fmt: skip

    def ran(self) -> race.Ran:
        return race.Ran(self.asked(), self.places, self.ready.timestamp())


class Fields:
    """Forecasts of races to come, or gone by. ``draws`` is how often each is run."""

    interface = INTERFACE
    interventions = frozenset()
    name = "fields-v1"

    def __init__(self, sport: Sport, races: Iterable[Listing], *, draws: int = DRAWS, seed: int = 1,
                 track: Mapping[str, Mapping] | None = None):  # fmt: skip
        if type(draws) is not int or draws < 1:
            raise ValueError("run each race at least once")
        self.sport, self.draws, self.seed, self.track = sport, draws, seed, dict(track or {})
        self.races: dict[EventKey, Listing] = {}
        for r in races:
            if r.event.sport != sport.key:
                raise ValueError(f"{r.event} is not of {sport.key}")
            if r.event in self.races:
                raise ValueError(f"{r.event} is given twice")
            self.races[r.event] = r
        if len({(e.sport, e.competition) for e in self.races}) > 1:
            raise ValueError("give the races of one competition")
        self._ids = _index(self.races)
        self._told: dict[EventKey, tuple[race.Field, int, str]] = {}
        self._replay()

    def _replay(self) -> None:
        asked = sorted(self.races.values(), key=lambda r: (r.at, str(r.event)))
        done = sorted((r for r in asked if r.places is not None),
                      key=lambda r: (r.ready, str(r.event)))  # fmt: skip
        ready, model, name, learned = [r.ready for r in done], None, "", 0
        refits = Refits()
        for r in asked:
            out = bisect_right(ready, r.at)
            if out < race.LEAST:
                continue
            if refits.due(done, out, lambda d: len(d.places) < len(d.entries)):
                found = race.fit([d.ran() for d in done[:out]])
                model, name = found.model(), digest(canonical(repr((found.pace, found.drop))))
                learned = out
            for d in done[learned:out]:
                model.learn(d.ran())
            learned = out
            self._told[r.event] = model.forecast(r.asked()), out, name

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint.pregame

    def events(self):
        return tuple(self._told)

    def _one(self, event, at=None) -> Listing:
        few = f"{{}} is not among the races, or fewer than {race.LEAST} were out before it"
        key = _pick(event, self._told, self._ids, few)
        if key not in self._told:
            raise Unsupported(few.format(key))
        found = self.races[key]
        if at is not None and found.at > instant(at):
            raise Unsupported(f"{key} is forecast at {found.at}, which is later")
        return found

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime:
        return self._one(event, at).at

    def outcome(self, event: EventKey | str, at: datetime | None = None) -> dict | None:
        r = self._one(event, at)
        if r.places is None or (at is not None and r.ready > instant(at)):
            return None
        places = np.array([r.places.get(n, np.inf) for n in r.entries], dtype=float)
        return _columns(r.entries, places[None], one=True)

    def forecast(self, event, *, checkpoint, known=None, state=None, scenario=None, at=None):
        _allow(self, scenario)
        if not checkpoint.pregame:
            raise Unsupported(f"{self.name} forecasts before a race only")
        r = self._one(event, at)
        told, learned, settings = self._told[r.event]
        many = len(told.names)
        seed = int(digest(canonical([self.seed, str(r.event)]))[:15], 16)
        rng = np.random.default_rng(seed)
        values, ways = np.linalg.eigh((told.cov + told.cov.T) / 2)
        speed = told.mean + rng.standard_normal((self.draws, many)) @ (
            ways * np.sqrt(np.maximum(values, 0))
        ).T
        speed += race.LUCK * rng.standard_normal(speed.shape)
        speed[rng.random(speed.shape) < told.drops] = -np.inf
        block = Block.draws(_columns(told.names, -speed), f"{self.name} places")
        inputs = [told.mean.tolist(), told.cov.tolist(), told.drops.tolist()]
        provenance = Provenance(
            sport=r.event.sport, competition=r.event.competition, season=r.event.season,
            event_id=r.event.event_id, home="", away="", as_of=r.at, checkpoint="pregame",
            horizon="final", adapter=self.name, models=((self.name, digest(canonical(inputs))),),
            references={
                "released_results": learned, "settings": settings,
                "simulation": {"draws": self.draws, "seed": self.seed},
            },
            assumptions=(
                "whether one drops out has nothing to do with whether another does",
                "how one does has nothing to do with who else is there",
            ),
            inputs={"entrants": list(told.names)},
        )  # fmt: skip
        return Future([Branch(1.0, (block,))], provenance, raw=told, track=self.track)


def _columns(names, order: np.ndarray, *, one: bool = False) -> dict:
    """Place and dropping out of each, from numbers that are lowest for the first and infinite for who is out."""
    out = np.isinf(order)
    ranked = np.sort(order, axis=1)
    place = np.empty(order.shape, dtype=np.int64)
    for row, (line, held) in enumerate(zip(ranked, order, strict=True)):
        place[row] = np.searchsorted(line, held) + 1  # A tie shares the better place.
    found = {}
    for i, n in enumerate(names):
        for what, x in (("place", place[:, i]), ("out", out[:, i].astype(np.int64))):
            found["entrant", n, what] = int(x[0]) if one else x
    return found


__all__ = ["Fields", "Listing", "entrant", "field_sport"]
