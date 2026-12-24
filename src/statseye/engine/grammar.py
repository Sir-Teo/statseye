"""One vocabulary for what happens in a sporting event, and state derived from it.

An ``Action`` is one thing that happened: a period starting, a score, a
turnover. Every sport uses the same few kinds and shared attributes, and
keeps its own details in ``detail``. A ``State`` is never stored. It is
what a sport's rules produce by applying actions in order, so the score at
any moment follows from the plays that led to it.

Actions are versioned like ledger facts. A correction is a higher revision
of the same action, and a withdrawal removes it. ``current`` picks what
was accepted at a cutoff, so state can be derived as of any time.

An action is identified by its ``key`` when the source gives each play a
stable one, and by its sequence number otherwise. ``sequence`` is then
only the action's place in the order, and a correction may move it.

Two times matter for a score at a named moment. ``scoreboard`` gives the
score as the actions now describe it, available once every action it rests
on had arrived. ``decision`` gives the first time the feed showed the
moment had passed, with the score it showed then.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from numbers import Real
from types import MappingProxyType
from typing import NamedTuple, Protocol, runtime_checkable

from ..core import Fact, Scope, identifier, instant
from .future import EventKey
from .sports import Checkpoint, GameState, Sport
from .timing import TIMING, policy

KINDS = (
    "period_start",
    "period_end",
    "end",
    "score",
    "attempt",
    "turnover",
    "foul",
    "stoppage",
    "substitution",
    "play",
)
"""Shared kinds. ``attempt`` is a try at scoring that failed. ``play`` is anything else."""
SIDES = ("home", "away")
ORIGINS = ("observed", "inferred")
PHASES = ("pregame", "live", "break", "final")
BASES = ("recorded", "reported", "estimated")
"""How a time of arrival is known, strongest first. The ledger's own terms."""
FACT = "action"
SIMULATED = "simulated"
"""The group every made-up action belongs to. No such action becomes a ledger fact."""
KEYED = "key:"
"""What the ledger name of a keyed action starts with."""
_TIMES = {"recorded": "received_at", "reported": "published_at", "estimated": "ready_at"}


class Illegal(ValueError):
    """An action the sport's rules do not allow in the current state."""


def _frozen(mapping) -> Mapping:
    return MappingProxyType(dict(mapping))


@dataclass(frozen=True, slots=True)
class Action:
    """One thing that happened in an event.

    ``sequence`` orders the event's actions. ``key`` is the source's own
    stable name for the action, when it has one: corrections and
    withdrawals then follow the key, and a correction may change the
    sequence. Without a key the sequence number is the identity.
    ``side`` and ``points`` mean the same in every sport.
    ``detail`` holds what only one sport has, such as down and distance.
    ``groups`` names the larger units an action belongs to, such as a
    drive or a lineup stint. They need not nest. ``origin`` says whether
    the source reported the action or a translator inferred it. That is
    separate from when it became available.

    ``available_at`` is when the action could first be used. ``basis`` says
    how that time is known: recorded on receipt, reported by the source, or
    estimated. ``effective_at`` is the source's own time for the action and
    never bounds a reading.
    """

    event: EventKey
    sequence: int
    kind: str
    period: int = 0
    clock: float | None = None
    """Seconds left in the period. None when the sport or the source has no clock."""
    side: str | None = None
    points: int = 0
    actors: tuple[str, ...] = ()
    detail: Mapping[str, object] = field(default_factory=dict)
    groups: Mapping[str, object] = field(default_factory=dict)
    origin: str = "observed"
    revision: int = 1
    available_at: datetime | None = None
    withdrawn: bool = False
    basis: str = "recorded"
    effective_at: datetime | None = None
    key: str | None = None

    def __post_init__(self):
        if not isinstance(self.event, EventKey):
            raise ValueError("an action belongs to an EventKey")
        if self.key is not None:
            object.__setattr__(self, "key", identifier(str(self.key)))
        for name in ("sequence", "period", "points", "revision"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.kind not in KINDS or self.origin not in ORIGINS:
            raise ValueError(f"unknown kind or origin: {self.kind!r}, {self.origin!r}")
        if self.basis not in BASES:
            raise ValueError(f"basis is one of {BASES}")
        if self.side is not None and self.side not in SIDES:
            raise ValueError("side is home, away or None")
        if (self.kind == "score") != (self.points > 0) or (self.points and self.side is None):
            raise ValueError("a score names a side and its points, and nothing else has points")
        if self.clock is not None and (
            isinstance(self.clock, bool) or not isinstance(self.clock, Real) or self.clock < 0
        ):
            raise ValueError("clock is seconds left in the period")
        object.__setattr__(self, "actors", tuple(str(a) for a in self.actors))
        object.__setattr__(self, "detail", _frozen(self.detail))
        object.__setattr__(self, "groups", _frozen(self.groups))
        for name in ("available_at", "effective_at"):
            if getattr(self, name) is not None:
                object.__setattr__(self, name, instant(getattr(self, name)))

    @property
    def id(self) -> str:
        """What a correction or withdrawal must match, and the name its ledger fact is filed under.

        A keyed action is filed as ``key:`` and its key, so a source's
        numeric play ID is never taken for a sequence number.
        """
        return f"{self.sequence:08d}" if self.key is None else KEYED + self.key

    @property
    def name(self) -> str:
        """The action as a person would point at it: its key, or its sequence number."""
        return str(self.sequence) if self.key is None else self.key

    def value(self) -> dict:
        """The action's content, as stored in a ledger fact.

        A keyed action stores its sequence here, since its fact is filed
        under the key.
        """
        body = self._content()
        if self.key is not None:
            body["sequence"] = self.sequence
        return body

    def _content(self) -> dict:
        return {
            "kind": self.kind,
            "period": self.period,
            "clock": self.clock,
            "side": self.side,
            "points": self.points,
            "actors": list(self.actors),
            "detail": dict(self.detail),
            "groups": dict(self.groups),
            "origin": self.origin,
        }

    def fact(self, source: str) -> Fact:
        """This action as an immutable ledger fact of kind ``action``."""
        if SIMULATED in self.groups:
            raise ValueError("a simulated action is not something that was observed")
        if self.available_at is None:
            raise ValueError("a ledger fact needs the time the action became available")
        return Fact(
            scope=Scope(self.event.sport, self.event.competition, self.event.season),
            event_id=self.event.event_id,
            source=source,
            kind=FACT,
            subject=self.id,
            revision=self.revision,
            basis=self.basis,
            effective_at=self.effective_at,
            value=None if self.withdrawn else self.value(),
            withdrawn=self.withdrawn,
            **{_TIMES[self.basis]: self.available_at},
        )

    @classmethod
    def of(cls, fact: Fact) -> "Action":
        """Read an ``action`` fact back."""
        if fact.kind != FACT:
            raise ValueError(f"expected an action fact, not {fact.kind}")
        body = dict(kind="play") if fact.withdrawn else dict(fact.data)
        body["actors"] = tuple(body.get("actors", ()))
        if fact.subject.startswith(KEYED):
            body["key"] = fact.subject[len(KEYED) :]
            if fact.withdrawn:
                # A withdrawal holds no content. Its place in the order no longer matters.
                body["sequence"] = 0
            elif "sequence" not in body:
                raise ValueError(f"keyed action {body['key']!r} has no sequence")
        elif "sequence" in body:
            raise ValueError("an action filed under its sequence number carries no other")
        elif fact.subject.isascii() and fact.subject.isdigit():
            body["sequence"] = int(fact.subject)
        else:
            raise ValueError(f"action {fact.subject!r} has neither a key nor a sequence number")
        return cls(
            event=EventKey.of(fact.scope, fact.event_id),
            revision=fact.revision,
            available_at=fact.available_at,
            withdrawn=fact.withdrawn,
            basis=fact.basis,
            effective_at=fact.effective_at,
            **body,
        )


@dataclass(frozen=True, slots=True)
class State:
    """Where an event stands after some of its actions. Derived, never stored."""

    phase: str = "pregame"
    period: int = 0
    clock: float | None = None
    home: int = 0
    away: int = 0
    periods: tuple[tuple[int, int], ...] = ()
    """Points by period, home then away."""
    possession: str | None = None
    sequence: int = -1
    """The last action applied."""
    applied: int = 0
    skipped: int = 0
    """Illegal actions passed over when not reducing strictly."""
    extras: Mapping[str, object] = field(default_factory=dict)

    @property
    def lead(self) -> int:
        return self.home - self.away

    def to_dict(self) -> dict:
        return {
            "phase": self.phase,
            "period": self.period,
            "clock": self.clock,
            "home": self.home,
            "away": self.away,
            "periods": [list(p) for p in self.periods],
            "possession": self.possession,
            "sequence": self.sequence,
            "applied": self.applied,
            "skipped": self.skipped,
            "extras": dict(self.extras),
        }


@runtime_checkable
class SportRules(Protocol):
    """How one sport turns actions into state. Deterministic and free of I/O."""

    sport: Sport

    def initial(self) -> State: ...

    def legal(self, state: State, action: Action) -> str | None:
        """Why the action cannot happen now, or None when it can."""

    def apply(self, state: State, action: Action) -> State: ...

    def terminal(self, state: State) -> bool: ...

    def elapsed(self, state: State) -> float:
        """Progress in the sport's own measure: regulation seconds played, or periods completed."""

    def complete(self, state: State) -> bool:
        """Whether the event ended having run its course, and not early."""

    def winner(self, state: State) -> str | None:
        """The side that won an event that has ended, or None for a draw or no result."""

    def valid_final(self, state, home: int, away: int, *, regulation: bool = False) -> bool:
        """Whether the event can end at this score, from the score ``state`` has now.

        ``state`` is anything with the ``home`` and ``away`` score so far,
        or None before play. With ``regulation`` the score is the one
        regulation ends with, which in some sports may be level when the
        event's own cannot. This says what is possible, not what is likely:
        a forecast may give any legal score any probability.
        """

    def valid_result(
        self, state, result, home=None, away=None, *, regulation: bool = False
    ) -> bool:
        """Whether the event can end with this result: 1 a home win, -1 an away win, 0 a draw.

        With a final score, whether the two can go together. With
        ``regulation`` the score is the one regulation ends with and the
        result is still the event's, so a level score decides nothing.
        """


def timed_final(sport: Sport, state, home, away, *, regulation: bool = False) -> bool:
    """What every sport of timed periods says of a final score, with or without event rules.

    A score never falls, and it is level only where regulation ends or
    in a sport with draws.
    """
    if not (whole(home) and whole(away)):
        return False
    if home < (state.home if state else 0) or away < (state.away if state else 0):
        return False
    return home != away or regulation or sport.draws


def whole(value) -> bool:
    """Whether a score is a whole number, however it is stored."""
    return isinstance(value, Real) and float(value).is_integer()


def timed_result(
    sport: Sport, state, result, home=None, away=None, *, regulation: bool = False
) -> bool:
    """What every sport of timed periods says of a result, alone or beside a final score.

    A result is a home win, an away win or, in a sport with draws, a
    draw. The side ahead at the end has won. A level score at the end of
    the event is a draw. A level score at the end of regulation leaves
    the result open, since the extra periods decide it.
    """
    if result not in (-1, 0, 1) or (result == 0 and not sport.draws):
        return False
    if home is None or away is None:
        return True
    ahead = (home > away) - (home < away)
    if ahead:
        return result == ahead
    return regulation or result == 0


def first_final(need: int, state, home, away) -> bool:
    """What a sport that is over once one side has won ``need`` says of a final score.

    One side has exactly ``need``, the other fewer, and neither has lost
    any. Nothing is played after the last one that was needed.
    """
    now = (state.home, state.away) if state else (0, 0)
    if not (whole(home) and whole(away)) or home < now[0] or away < now[1]:
        return False
    if max(now) >= need:
        return (home, away) == now
    return max(home, away) == need and min(home, away) < need


def first_result(need: int, state, result, home=None, away=None) -> bool:
    """What such a sport says of a result: the side with more has won, and a win stays won."""
    if result not in (-1, 1):
        return False
    now = (state.home, state.away) if state else (0, 0)
    if max(now) >= need and result != (1 if now[0] > now[1] else -1):
        return False
    if home is None or away is None:
        return True
    return result == (home > away) - (home < away)


class Moment(NamedTuple):
    """The scoreboard at a named moment, when it could first be used, and how that is known.

    ``at`` is the latest arrival among the actions the score rests on, so
    the same score is derived from the actions bounded at ``at``. ``basis``
    is the weakest time basis among them.
    """

    state: GameState
    at: datetime | None
    basis: str | None = None


def _passed(rules: "SportRules", state: State, target: float) -> bool | None:
    """Whether a state shows a moment has passed, and whether the state is that moment.

    None while the moment has not passed. True when the state stands at
    the moment: a period has ended exactly there, or the event ran its
    course before reaching it, so its final score is the score at every
    later moment. False when play has gone beyond the moment, which is
    then the state before.
    """
    elapsed = rules.elapsed(state)
    if elapsed > target:
        return False
    if state.phase == "live":
        return None
    if elapsed == target or (target <= rules.sport.regulation and rules.complete(state)):
        return True
    return None


def _same(a: Action, b: Action) -> bool:
    if a != b:
        raise ValueError(f"{a.event} #{a.name} has two versions of revision {a.revision}")
    return True


class _Held(dict):
    """The version in force for each action, by identity, and how far back each has stood.

    ``low`` is the earliest place in the order any version of an action
    has held. ``seen`` holds the revisions supplied for each action: when
    some are missing, that place is not known.
    """

    __slots__ = ("low", "seen")

    def __init__(self):
        super().__init__()
        self.low: dict[str, int] = {}
        self.seen: dict[str, set[int]] = {}

    def take(self, action: Action) -> bool:
        """Note one version. True when it now stands for its action."""
        name = action.id
        held = self.get(name)
        if held is not None and action.revision == held.revision:
            _same(action, held)
            return False
        self.seen.setdefault(name, set()).add(action.revision)
        if not action.withdrawn:
            low = self.low.get(name)
            if low is None or action.sequence < low:
                self.low[name] = action.sequence
        if held is not None and action.revision < held.revision:
            return False
        self[name] = action
        return True

    def ordered(self) -> list[Action]:
        """The accepted actions in order. Two at one place fall in the order of their names."""
        return sorted((a for a in self.values() if not a.withdrawn), key=_place)

    def rests(self, name: str, through: int) -> bool:
        """Whether a reduction up to one place in the order depends on this action's versions."""
        version = self[name]
        low = self.low.get(name)
        if low is not None and low <= through:
            return True
        # A keyed action may have stood earlier in a version that was not supplied.
        unknown = version.key is not None and len(self.seen[name]) < version.revision
        return unknown or (low is None and version.sequence <= through)


def _place(action: Action):
    return action.sequence, action.id


def _versions(actions: Iterable[Action], cutoff: datetime | None = None) -> _Held:
    """The version in force for each action at a cutoff, withdrawals included."""
    bound = None if cutoff is None else instant(cutoff)
    best = _Held()
    event = None
    for action in actions:
        if bound is not None:
            if action.available_at is None:
                raise ValueError("an action without an availability time cannot be bounded")
            if action.available_at > bound:
                continue
        if event is None:
            event = action.event
        elif action.event != event:
            raise ValueError("actions from more than one event")
        best.take(action)
    return best


def current(actions: Iterable[Action], cutoff: datetime | None = None) -> list[Action]:
    """The actions accepted at a cutoff, in order.

    For each action the highest revision available by the cutoff wins. A
    withdrawal removes it. The result does not depend on the order the
    actions arrive in.
    """
    return _versions(actions, cutoff).ordered()


def _evidence(versions: _Held, through: int):
    """When everything up to one place in the order had arrived, and on what basis.

    Every version counts, a withdrawal too: the reduction would differ
    without it. So does a correction that moved an action from before that
    place to after it.
    """
    used = [v for name, v in versions.items() if versions.rests(name, through)]
    if any(v.available_at is None for v in used):
        return None, None
    if not used:
        return None, None
    return (
        max(v.available_at for v in used),
        max((v.basis for v in used), key=BASES.index),
    )


def _walk(rules, actions, cutoff, strict):
    """Each current action, the state after it, and whether it was accepted."""
    state = rules.initial()
    for action in current(actions, cutoff):
        if not strict and rules.legal(state, action) is not None:
            state = replace(state, skipped=state.skipped + 1)
            yield action, state, False
            continue
        state = rules.apply(state, action)
        yield action, state, True


def trace(
    rules: SportRules,
    actions: Iterable[Action],
    *,
    cutoff: datetime | None = None,
    strict: bool = True,
) -> Iterator[tuple[Action, State]]:
    """Each accepted action with the state after it.

    An illegal action raises ``Illegal``. With ``strict=False`` it is passed
    over and counted in ``State.skipped``.
    """
    for action, state, accepted in _walk(rules, actions, cutoff, strict):
        if accepted:
            yield action, state


def reduce(
    rules: SportRules,
    actions: Iterable[Action],
    *,
    cutoff: datetime | None = None,
    strict: bool = True,
) -> State:
    """The state after every action accepted at the cutoff."""
    state = rules.initial()
    for _, state, _ in _walk(rules, actions, cutoff, strict):  # noqa: B007
        pass
    return state


def refused(rules: SportRules, actions: Iterable[Action]) -> tuple[State, list[Action]]:
    """The state with every illegal action passed over, and those that were."""
    state, found = rules.initial(), []
    for action, after, accepted in _walk(rules, actions, None, False):
        state = after
        if not accepted:
            found.append(action)
    return state, found


class _Seek:
    """An event's actions arriving over time, reduced until they show one moment has passed.

    Feed versions in order of arrival with ``add``. ``moment`` then answers
    for everything added so far. An action that extends the sequence is
    applied in place. One that lands at or before what was already reduced
    starts the reduction again.
    """

    __slots__ = ("rules", "target", "versions", "top", "stale", "state", "broken", "found", "lost")

    def __init__(self, rules: "SportRules", target: float):
        self.rules, self.target = rules, target
        self.versions = _Held()
        self.top = -1
        self.stale = False
        self._reset()

    def _reset(self):
        self.state = self.rules.initial()
        self.broken = self.lost = False
        self.found = None

    def add(self, action: Action) -> None:
        held = self.versions.get(action.id)
        if not self.versions.take(action):
            return
        fresh = held is None and not action.withdrawn and action.sequence > self.top
        if not action.withdrawn:
            self.top = max(self.top, action.sequence)
        if fresh:
            if not self.stale:
                self._step(action)
        elif self.found is None or self._reaches(held, action):
            self.stale = True

    def _reaches(self, held: Action | None, action: Action) -> bool:
        """Whether a correction touches the part of the order the found moment rests on."""
        through = self.found[0]
        places = [v.sequence for v in (held, action) if v is not None and not v.withdrawn]
        # A withdrawal of something never seen here says nothing about where it stood.
        return not places or min(places) <= through

    def _step(self, action: Action) -> None:
        if self.found or self.broken or self.lost:
            return
        try:
            state = self.rules.apply(self.state, action)
        except Illegal:
            self.broken = True
            return
        here = _passed(self.rules, state, self.target)
        if here is not None:
            chosen = state if here else self.state
            if chosen is self.state and chosen.phase == "live" and chosen.clock is None:
                # Without a clock a moment inside a period cannot be placed.
                self.lost = True
                return
            extras = {"period": chosen.period, "sequence": chosen.sequence}
            self.found = (
                action.sequence,
                GameState(self.target, chosen.home, chosen.away, extras),
            )
        self.state = state

    def moment(self) -> Moment | None:
        """The moment as everything added so far shows it, or None."""
        if self.stale:
            self._reset()
            self.stale = False
            for action in self.versions.ordered():
                self._step(action)
        if self.found is None:
            return None
        through, state = self.found
        return Moment(state, *_evidence(self.versions, through))


def _target(rules: "SportRules", checkpoint) -> float:
    checkpoint = rules.sport.checkpoint(checkpoint)
    if checkpoint.pregame:
        raise ValueError("the scoreboard starts with the first period")
    return checkpoint.elapsed


def _arrivals(actions: Iterable[Action], until: datetime | None):
    """Versions grouped by time of arrival, earliest first."""
    bound = None if until is None else instant(until)
    kept = []
    for action in actions:
        if action.available_at is None:
            raise ValueError("an action without an availability time cannot be placed in time")
        if bound is None or action.available_at <= bound:
            kept.append(action)
    if len({a.event for a in kept}) > 1:
        raise ValueError("actions from more than one event")
    kept.sort(key=lambda a: (a.available_at, a.sequence, a.revision))
    group: list[Action] = []
    for action in kept:
        if group and action.available_at != group[0].available_at:
            yield group[0].available_at, group
            group = []
        group.append(action)
    if group:
        yield group[0].available_at, group


def scoreboard(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    cutoff: datetime | None = None,
) -> Moment | None:
    """The score at a named moment of regulation, once the actions show it has passed.

    A period boundary is reached when its period ends. A moment inside a
    period has passed when a later action appears. Returns None while the
    accepted actions do not yet show that, or when actions without a clock
    make the moment impossible to place.

    The moment's time is when the last action it rests on arrived,
    corrections and withdrawals included. Asking again bounded at that time
    gives the same score. For the score a forecast made during the game
    would have seen, use ``decision``.
    """
    target = _target(rules, checkpoint)
    versions = _versions(actions, cutoff)
    held = rules.initial()
    for action in versions.ordered():
        state = rules.apply(held, action)
        here = _passed(rules, state, target)
        if here is not None:
            chosen = state if here else held
            if chosen is held and held.phase == "live" and held.clock is None:
                return None
            extras = {"period": chosen.period, "sequence": chosen.sequence}
            return Moment(
                GameState(target, chosen.home, chosen.away, extras),
                *_evidence(versions, action.sequence),
            )
        held = state
    return None


def _over(rules: "SportRules", versions: _Held) -> bool:
    """Whether these versions already show regulation has ended."""
    end = _Seek(rules, float(rules.sport.regulation))
    for action in sorted(versions.values(), key=_place):
        end.add(action)
    return end.moment() is not None


def decision(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    until: datetime | None = None,
    in_play: bool = False,
) -> Moment | None:
    """The first time the feed showed a moment had passed, and the score it showed then.

    This is what a forecast made at that moment could have used. Corrections
    that arrive afterwards do not move it. While the actions that had
    arrived break the sport's rules, the feed shows nothing. Every action
    needs a time of arrival.

    With ``in_play``, the game must still have been in play: a moment the feed
    first showed together with the end of regulation is None, because by
    then there was nothing left to forecast.
    """
    found, hindsight = first(rules, actions, checkpoint, until=until, in_play=in_play)
    return None if hindsight else found


def first(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    until: datetime | None = None,
    in_play: bool = True,
) -> tuple[Moment | None, bool]:
    """``decision`` without the in-play rule applied, and whether that rule would refuse it.

    The second value is True when the feed first showed the moment together
    with the end of regulation. It is always False when ``in_play`` is off.
    """
    seek = _Seek(rules, _target(rules, checkpoint))
    for _, group in _arrivals(actions, until):
        for action in group:
            seek.add(action)
        found = seek.moment()
        if found is not None:
            return found, in_play and _over(rules, seek.versions)
    return None, False


QUALITIES = ("observed", "backlog", "delayed", "hindsight", "unavailable")
"""How a feed came to show a moment, from the best for judging a forecast's timing to the worst."""


class Sighting(NamedTuple):
    """How a feed came to show one moment of an event.

    ``quality`` says whether a forecast dated at the showing was one that
    could have been made in time:

    - ``observed``: an earlier receipt showed the event short of the
      moment, so it was crossed while the feed was being followed.
    - ``backlog``: the first thing received for the event already showed
      the moment passed. The score is right. When it was reached is not
      known, only that it was before collection began.
    - ``delayed``: crossed while followed, and shown more than the
      allowed time after the source's own time for it, or after a gap
      in collection longer than that.
    - ``hindsight``: first shown together with the end of regulation.
    - ``unavailable``: the times are not receipts, or the actions break
      the rules or cannot place the moment.

    ``before`` is the last receipt before the showing and ``waited`` the
    seconds between the two: the moment was crossed, as the source told
    it, somewhere in that span. ``lag`` is the seconds from the source's
    own time for the action that showed it to its receipt. It measures
    the source's stamps as much as its delay, and is None without one.
    """

    quality: str
    moment: Moment | None = None
    before: datetime | None = None
    waited: float | None = None
    lag: float | None = None


def sighting(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    until: datetime | None = None,
    receipts: Iterable[datetime] | None = None,
    late: float | None = None,
) -> Sighting | None:
    """How the feed came to show a moment, or None while it has not.

    ``first`` says when a moment was first shown. This says what that
    time is worth. Pass every version of the event's actions.
    ``receipts`` are the times anything was received for the event,
    such as each snapshot an intake took, whether or not it changed an
    action: with them a quiet stretch of play is not taken for a gap in
    collection. Without them the times the actions arrived stand in,
    and only the source's own stamps can show a delay. Only the receipts
    up to the showing say anything about it: records that begin later
    leave it judged by the arrivals, as it was before they began.
    ``late`` is the most seconds a showing may trail and still count as
    observed, as the default ``Timing`` has it when left out.
    """
    allowed = policy(TIMING, late)
    looked = None if receipts is None else [instant(r) for r in receipts]
    seek = _Seek(rules, _target(rules, checkpoint))
    earlier = None
    for at, group in _arrivals(actions, until):
        for action in group:
            seek.add(action)
        found = seek.moment()
        if found is None:
            earlier = at
            continue
        if _over(rules, seek.versions):
            return Sighting("hindsight", found)
        if found.basis != "recorded":
            return Sighting("unavailable", found)
        # What was recorded after the showing cannot say how it came about.
        record = [r for r in looked or () if r <= at]
        # An action that arrived was received too, whether or not a record was kept of it.
        before = [r for r in record if r < at] + ([] if earlier is None else [earlier])
        if not before:
            return Sighting("backlog", found)
        earlier = max(before)
        waited = (at - earlier).total_seconds()
        through = seek.found[0]
        told = next(
            (a.effective_at for a in seek.versions.ordered() if a.sequence == through), None
        )
        lag = None if told is None else (at - told).total_seconds()
        slow = allowed.slow(lag, waited if record else None)
        return Sighting("delayed" if slow else "observed", found, earlier, waited, lag)
    if seek.broken or seek.lost:
        return Sighting("unavailable")
    return None


def decisions(
    rules: SportRules,
    arrivals: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    in_play: bool = False,
) -> dict[EventKey, Moment]:
    """The decision of every event in one stream of versions, read in order of arrival.

    The stream may mix events. Each event's versions must come in order of
    arrival, as a ledger view's changes do. Equals ``decision`` event by
    event, in one pass, and ``in_play`` means the same.
    """
    target = _target(rules, checkpoint)
    seeks: dict[EventKey, _Seek] = {}
    pending: dict[EventKey, datetime] = {}
    found: dict[EventKey, Moment] = {}
    settled: set[EventKey] = set()

    def settle(event):
        shown = seeks[event].moment()
        if shown is not None:
            if not (in_play and _over(rules, seeks[event].versions)):
                found[event] = shown
            settled.add(event)
            del seeks[event]

    for action in arrivals:
        event = action.event
        if event in settled:
            continue
        if action.available_at is None:
            raise ValueError("an action without an availability time cannot be placed in time")
        if event in pending and action.available_at != pending[event]:
            if action.available_at < pending[event]:
                raise ValueError(f"{event} is not in order of arrival")
            settle(event)
            if event in settled:
                continue
        pending[event] = action.available_at
        seeks.setdefault(event, _Seek(rules, target)).add(action)
    for event in list(seeks):
        settle(event)
    return found


def timeline(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoints: Sequence[Checkpoint | str],
    *,
    until: datetime | None = None,
) -> list[tuple[datetime, dict[str, tuple[int, int, int] | None]]]:
    """What one game teaches about each moment, at every time that changed.

    Each entry is a time and, per moment, the lead then and each side's
    scoring from there to the end of regulation. The first entry comes when
    the feed first showed regulation had ended. A later one follows each
    correction that changed a figure. A value of None means the feed at
    that time no longer showed the game finishing regulation, or that
    moment. Entries up to any time do not depend on what arrived after it.
    """
    marks = [rules.sport.checkpoint(c) for c in checkpoints]
    end = _Seek(rules, float(rules.sport.regulation))
    seeks = [_Seek(rules, _target(rules, c)) for c in marks]
    empty = {c.label: None for c in marks}
    entries, last = [], empty
    for at, group in _arrivals(actions, until):
        for action in group:
            end.add(action)
            for seek in seeks:
                seek.add(action)
        final = end.moment()
        taught = dict(empty)
        if final is not None:
            for mark, seek in zip(marks, seeks, strict=True):
                then = seek.moment()
                if then is not None:
                    taught[mark.label] = (
                        then.state.lead,
                        final.state.home - then.state.home,
                        final.state.away - then.state.away,
                    )
        if taught != last:
            entries.append((at, taught))
            last = taught
    return entries


def remainder(
    rules: SportRules,
    actions: Iterable[Action],
    checkpoint: Checkpoint | str,
    *,
    cutoff: datetime | None = None,
) -> tuple[int, int, int] | None:
    """The lead at a moment and each side's scoring from there to the end of regulation.

    This is what an in-play table learns from one finished game. None until
    regulation has ended. ``timeline`` gives the same figures with the time
    each became known.
    """
    actions = list(_versions(actions, cutoff).values())
    then = scoreboard(rules, actions, checkpoint)
    final = scoreboard(rules, actions, Checkpoint("regulation", float(rules.sport.regulation)))
    if then is None or final is None:
        return None
    return (
        then.state.lead,
        final.state.home - then.state.home,
        final.state.away - then.state.away,
    )


def grouped(actions: Iterable[Action], name: str) -> dict[object, list[Action]]:
    """Actions by one of their larger units, such as ``drive``. Units may overlap others."""
    found = defaultdict(list)
    for action in actions:
        if name in action.groups:
            found[action.groups[name]].append(action)
    return dict(found)


def plays(view, event_id: str, cutoff: datetime, *, source: str | None = None) -> list[Action]:
    """An event's actions as a ledger view held them at a cutoff, from one source or any."""
    return current(
        Action.of(f)
        for f in view.snapshot(event_id, instant(cutoff)).facts
        if f.kind == FACT and (source is None or f.source == source)
    )


def versions(view, event_id: str, until: datetime, *, source: str | None = None) -> list[Action]:
    """Every version of an event's actions a ledger view had received by a time.

    Unlike ``plays`` this keeps superseded versions and withdrawals, which
    ``decision`` and ``timeline`` need to follow the feed through time.
    """
    return [
        Action.of(f)
        for f in view.changes(instant(until), kind=FACT, event_id=event_id)
        if source is None or f.source == source
    ]


__all__ = [
    "BASES",
    "FACT",
    "KINDS",
    "ORIGINS",
    "PHASES",
    "QUALITIES",
    "SIDES",
    "Action",
    "Illegal",
    "Moment",
    "Sighting",
    "SportRules",
    "State",
    "current",
    "decision",
    "decisions",
    "first",
    "grouped",
    "plays",
    "reduce",
    "remainder",
    "scoreboard",
    "sighting",
    "timeline",
    "trace",
    "versions",
]
