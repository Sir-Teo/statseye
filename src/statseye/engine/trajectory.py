"""One event played on, action by action, to an end its sport's rules allow.

A policy says what may come next and with what chance. The runtime draws
one, has the rules check it, applies it and asks again, until the rules
say the event is over.

    policy = Possessions(Attack(two=0.38, three=0.12, lost=0.13), Attack(two=0.36, three=0.12, lost=0.14))
    told = play(BASKETBALL_RULES, policy, event, actions=recorded, seed=7)
    told.state.home, told.state.away
    told.units().level("possession")
    policy.law(told.begun)            # every way it could have ended, exactly

A policy's numbers are supplied, not fitted. It is a way of working
through what follows from them, not a claim about any team.

Each choice takes one random number addressed by the seed, the event,
the draw and the step, so a trajectory is the same however it is
reached. Made-up actions say so in ``groups`` and have no time of
arrival, and a ledger refuses them.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from math import ceil, fsum
from typing import NamedTuple

import numpy as np

from ..core import canonical, digest
from .future import EventKey, Unsupported
from .grammar import SIDES, SIMULATED, Action, Illegal, SportRules, State, current, reduce
from .rules import BASKETBALL_RULES, SOCCER_RULES, described
from .season.providers import Law, mix
from .season.streams import SAMPLER, uniforms
from .season.tennis import Match

OTHER = {"home": "away", "away": "home"}
MOST = 20_000
"""Steps after which a policy is taken never to end."""
BLOCK = 512
LEADS = 200
"""Leads past this many points are looked up as this many."""


class Choice(NamedTuple):
    """One thing that may come next."""

    chance: float
    label: str
    """What it is in a few words, the same for choices that differ only in the clock."""
    action: Mapping
    """The fields of its ``Action``: kind, period, clock, side, points and detail."""


class Policy:
    """What may come next in an event. Subclass it, or match it.

    ``choices`` depends only on the state, the action before and the
    policy's own numbers. Their chances add to 1. ``law`` gives every way
    the event can end from a state, exactly, where that can be worked out.
    """

    name = "policy"
    assumptions: tuple[str, ...] = ()

    def choices(self, state: State, last: Action | None) -> Sequence[Choice]:
        raise NotImplementedError

    def begin(self, rules: SportRules, actions: Sequence[Action]) -> State:
        """Where recorded actions leave the event, with who has the ball where they show it."""
        return reduce(rules, actions)

    def along(self, rules: SportRules, actions: Sequence[Action]) -> Iterator[tuple]:
        """Each reading of some recorded actions, with the state ``begin`` gives there."""
        from .semantics import readings

        return ((r, r.state) for r in readings(rules, actions))

    def law(self, state: State | None = None, last: Action | None = None) -> Law:
        raise Unsupported(f"{self.name} has no exact law. Play it many times instead")

    def to_dict(self) -> dict:
        raise NotImplementedError

    @property
    def id(self) -> str:
        return digest(canonical(self.to_dict()))[:16]


class Step(NamedTuple):
    """One made-up action and what it did to the home side's chance of winning."""

    action: Action
    label: str
    before: float
    after: float

    @property
    def moved(self) -> float:
        return self.after - self.before


@dataclass(frozen=True, eq=False)
class Trajectory:
    """One event from its first action to its last: what was recorded, then what was drawn."""

    event: EventKey
    rules: SportRules
    policy: Policy
    seed: int
    draw: int
    recorded: tuple[Action, ...]
    simulated: tuple[Action, ...]
    chances: tuple[float, ...]
    """The chance each simulated action had when it was chosen."""
    labels: tuple[str, ...]
    begun: State
    """Where the recorded actions left it."""
    state: State
    tries: int = 1
    """How many were drawn before one ended as it was asked to."""
    guided: bool = False
    """Whether each step was drawn given the ending, by the exact chance of still reaching it."""

    @property
    def actions(self) -> tuple[Action, ...]:
        return self.recorded + self.simulated

    def replay(self) -> State:
        """The state worked out again from the actions and the rules alone."""
        return reduce(self.rules, self.actions)

    def units(self):
        """Its periods and possessions, sequences or service games. See ``units``."""
        from .units import units

        return units(self.rules, self.actions)

    def steps(self) -> list["Step"]:
        """The home side's chance of winning after each made-up action, by the policy's own law."""
        state, last, found = self.begun, (self.recorded or (None,))[-1], []
        before = self.policy.law(state, last).wins()
        for action, label in zip(self.simulated, self.labels, strict=True):
            state, last = self.rules.apply(state, action), action
            after = self.policy.law(state, last).wins()
            found.append(Step(action, label, before, after))
            before = after
        return found

    @property
    def winner(self) -> int:
        """1 the home side, -1 the away side, 0 a draw."""
        return {"home": 1, "away": -1, None: 0}[self.rules.winner(self.state)]

    @property
    def result(self):
        """The ending as a season records it."""
        from .season.snapshot import Result

        return Result(self.winner, self.state.home, self.state.away)

    @cached_property
    def id(self) -> str:
        """Names the actions, the policy and where the numbers came from."""
        return digest(canonical(self.to_dict()))

    def to_dict(self) -> dict:
        return {
            "simulated": True,
            "event": list(self.event),
            "policy": self.policy.to_dict(),
            "rules": described(self.rules),
            "sampler": SAMPLER,
            "seed": self.seed,
            "draw": self.draw,
            "tries": self.tries,
            "guided": self.guided,
            "recorded": len(self.recorded),
            "actions": [{"sequence": a.sequence, **a.value()} for a in self.actions],
            "chances": list(self.chances),
            "final": {"home": self.state.home, "away": self.state.away, "winner": self.winner},
        }


def _numbers(seed, event, slot, draw, attempt):
    """The random numbers of one try at one event, a step at a time."""
    who, at = (event.sport, event.competition, event.season), 0
    address = f"{slot or event.event_id} | draw {draw} | try {attempt}"
    while True:
        yield from uniforms(seed, who, address, "action", at, BLOCK).tolist()
        at += BLOCK


def _pick(offered: Sequence[Choice], u: float) -> Choice:
    """The choice a number falls on, in the order they are offered."""
    reached, held = 0.0, None
    for choice in offered:
        if choice.chance > 0:
            held, reached = choice, reached + choice.chance
            if u < reached:
                break
    return held


def _checked(policy, state, last) -> Sequence[Choice]:
    offered = policy.choices(state, last)
    if not offered or any(not c.chance >= 0 for c in offered):
        raise ValueError(f"{policy.name} offers nothing, or a chance below zero, after {state}")
    if abs(fsum(c.chance for c in offered) - 1) > 1e-9:
        raise ValueError(f"the chances {policy.name} offers do not add up to 1")
    return offered


class _Given(NamedTuple):
    """A choice with its chance given an ending, and the one it had without."""

    chance: float
    label: str
    action: Mapping
    own: float


def _given(rules, offered, state, toward, event, sequence) -> list[_Given]:
    """The choices, each weighed by the chance that the ending is reached after it."""
    found = []
    for c in offered:
        if c.chance > 0:
            after = Action(event, sequence, groups={SIMULATED: 0}, **c.action)
            reach = toward(rules.apply(state, after), after)
            found.append(_Given(c.chance * reach, c.label, c.action, c.chance))
    whole = fsum(c.chance for c in found)
    if not whole > 0:
        raise Unsupported("that ending cannot be reached from here")
    return [c._replace(chance=c.chance / whole) for c in found]


def play(
    rules: SportRules,
    policy: Policy,
    event: EventKey,
    *,
    actions: Iterable[Action] = (),
    seed: int = 0,
    draw: int = 0,
    slot: str = "",
    attempt: int = 0,
    toward: Callable[[State, Action], float] | None = None,
) -> Trajectory:
    """Play an event on from its recorded actions until the rules say it is over.

    Recorded actions are read as they stand, with their corrections, and
    one the rules do not allow is refused. So is a choice of the policy's
    that they do not allow: it is never dropped and its chance never
    given to the others. A policy that goes on for ever is stopped with
    an error, and no unfinished event is returned as finished. ``slot``
    names what the random numbers are for, where that is not the event.

    ``toward`` gives the exact chance of some ending after each choice.
    The choices are then drawn given that ending. ``chances`` still holds
    the policy's own.
    """
    recorded = tuple(current(actions))
    if rules.sport.key != event.sport:
        raise ValueError(f"{event.event_id} is {event.sport}, and the rules are {rules.sport.key}")
    if any(SIMULATED in a.groups for a in recorded):
        raise ValueError("a recorded action was made up. Play on only from what was recorded")
    if any(a.event != event for a in recorded):
        raise ValueError("the recorded actions are of another event")
    begun = state = policy.begin(rules, recorded)
    last, sequence = (recorded[-1], recorded[-1].sequence) if recorded else (None, 0)
    made, chances, labels = [], [], []
    numbers = _numbers(seed, event, slot, draw, attempt)
    while not rules.terminal(state):
        if len(made) >= MOST:
            raise RuntimeError(f"{policy.name} has not ended {event.event_id} in {MOST:,} actions")
        offered = _checked(policy, state, last)
        sequence += 1
        if toward is not None:
            offered = _given(rules, offered, state, toward, event, sequence)
        choice = _pick(offered, next(numbers))
        last = Action(event, sequence, groups={SIMULATED: draw}, **choice.action)
        why = rules.legal(state, last)
        if why is not None:
            raise Illegal(f"{policy.name} offers {choice.label}: {why}")
        state = rules.apply(state, last)
        made.append(last)
        chances.append(choice.chance if toward is None else choice.own)
        labels.append(choice.label)
    return Trajectory(
        event, rules, policy, seed, draw, recorded, tuple(made), tuple(chances), tuple(labels),
        begun, state, attempt + 1, toward is not None,
    )  # fmt: skip


def play_to(
    rules: SportRules, policy: Policy, event: EventKey, winner: int, margin: int | None = None,
    home: int | None = None, *, actions: Iterable[Action] = (), most: int = 2_000, **how,
) -> Trajectory:  # fmt: skip
    """A trajectory that ends with a given winner, and margin or score where one is given.

    Whole trajectories are drawn until one does, so it comes from the
    policy's own chances given that ending. An ending so rare that none
    of ``most`` has it is drawn step by step instead, each choice weighed
    by the exact chance of still reaching it. That is the same
    distribution, worked out where the other is found by trying. An
    ending the policy's law gives no chance is refused at once.
    """

    def reach(law: Law) -> float:
        keep = law.winner == winner
        if margin is not None and law.margin is not None:
            keep &= law.margin == margin
        if home is not None and law.home is not None:
            keep &= law.home == home
        return float(law.chance[keep].sum())

    def holds(told: Trajectory) -> bool:
        ended = told.state
        return (
            told.winner == winner
            and margin in (None, ended.home - ended.away)
            and home in (None, ended.home)
        )

    # Read once and held: a source that can be read only once would leave nothing for the play.
    how["actions"] = actions = tuple(actions)
    begun = policy.begin(rules, current(actions))
    try:
        law = Law.of(_ended(rules, begun)) if rules.terminal(begun) else policy.law(begun)
    except Unsupported:
        law = None
    if law is not None and not reach(law) > 0:
        raise Unsupported(f"{policy.name} gives that ending no chance")
    for attempt in range(most):
        told = play(rules, policy, event, attempt=attempt, **how)
        if holds(told):
            return told
    if law is not None:
        told = play(
            rules, policy, event, attempt=most, toward=lambda s, a: reach(policy.law(s, a)), **how
        )
        if holds(told):
            return told
    raise Unsupported(f"none of {most:,} trajectories of {event.event_id} ended that way")


class Prospect(NamedTuple):
    """Something that may come next, how likely it is and how the event then ends."""

    label: str
    chance: float
    law: Law


def prospects(
    rules: SportRules, policy: Policy, state: State, last: Action | None = None,
    *, event: EventKey | None = None,
) -> list[Prospect]:  # fmt: skip
    """Everything that may come next, with the exact chances of every ending after it.

    Choices that differ only in the clock are put together. Weighted by
    their chances, the laws after them give the law before them.
    """
    event = event or EventKey(rules.sport.key, "any", "any", "any")
    held: dict[str, list[tuple[float, Law]]] = {}
    for choice in _checked(policy, state, last):
        if choice.chance > 0:
            after = Action(event, state.sequence + 1, groups={SIMULATED: 0}, **choice.action)
            law = policy.law(rules.apply(state, after), after)
            held.setdefault(choice.label, []).append((choice.chance, law))
    found = []
    for label, parts in held.items():
        chance = fsum(p for p, _ in parts)
        found.append(Prospect(label, chance, mix((p / chance, law) for p, law in parts)))
    return sorted(found, key=lambda p: (-p.chance, p.label))


def _law(chance: Mapping[int, float]) -> Law:
    """A law from the chance of each margin."""
    margin = np.array(sorted(m for m, p in chance.items() if p > 0))
    held = np.array([chance[int(m)] for m in margin])
    return Law(np.sign(margin), held / held.sum(), margin=margin)


@dataclass(frozen=True, slots=True)
class Attack:
    """What one side makes of having the ball in basketball: chances for each try at scoring."""

    two: float
    """It scores two."""
    three: float
    lost: float
    """It turns the ball over."""
    again: float = 0.25
    """It gets its own miss back."""

    def __post_init__(self):
        if (
            min(self.two, self.three, self.lost, self.again) < 0
            or self.again > 1
            or self.missed < 0
        ):
            raise ValueError("the chances of a possession are from 0 to 1 and add up to no more")

    @property
    def missed(self) -> float:
        return 1 - self.two - self.three - self.lost


class Possessions(Policy):
    """Basketball as tries at scoring that each take some seconds and end one way.

    ``times`` gives how long a try takes, in whole seconds, and how often.
    A try that would outlast the period is never made. Who opens each
    period is an even draw, where the rules of a league may say who. One
    point at a time is never scored: there are no fouls or free throws.
    Timeouts, the shot clock and playing for the last shot are not here.
    """

    name = "possessions"
    assumptions = (
        "every try at scoring has its side's one set of chances, whatever the score and clock",
        "who opens each period is an even draw, and there are no free throws",
    )

    def __init__(
        self,
        home: Attack,
        away: Attack,
        *,
        times: Mapping[int, float] | None = None,
        rules=BASKETBALL_RULES,
        note: str = "supplied",
    ):
        self.attacks = {"home": home, "away": away}
        self.times = dict(sorted((times or {8: 0.3, 14: 0.4, 20: 0.3}).items()))
        if any(type(t) is not int or t < 1 for t in self.times) or not (
            min(self.times.values()) >= 0 and abs(fsum(self.times.values()) - 1) < 1e-9
        ):
            raise ValueError("times are whole seconds above zero, with chances that add up to 1")
        self.rules, self.note, self._held, self._ahead = rules, note, {}, None
        for attack in (home, away):
            if not attack.two + attack.three > 0:
                raise ValueError("a side that never scores could leave a game level for ever")

    def begin(self, rules, actions):
        """The state, with the side a source's last actions show to have the ball."""
        held = [side for _, side in self._holders(rules, actions)]
        return replace(reduce(rules, actions), possession=held[-1] if held else None)

    def along(self, rules, actions):
        return ((r, replace(r.state, possession=side)) for r, side in self._holders(rules, actions))

    @staticmethod
    def _holders(rules, actions):
        """Each reading, with the side that has the ball after it where one is shown to."""
        from .semantics import readings

        holder = None
        for reading in readings(rules, actions):
            if reading.action.kind == "period_start":
                holder = None
            holder = reading.after or holder
            yield reading, holder if holder in SIDES else None

    def choices(self, state, last):
        period, regular = state.period, len(self.rules.sport.periods)
        if state.phase != "live":
            if state.phase == "break" and period >= regular and state.lead:
                return [Choice(1.0, "the game ends", dict(kind="end", period=period))]
            return [Choice(1.0, "a period starts", dict(kind="period_start", period=period + 1))]
        here, side = dict(period=period, clock=state.clock), state.possession
        missed = last is not None and last.kind == "attempt" and SIMULATED in last.groups
        if missed:
            shooter = last.side
            again = self.attacks[shooter].again
            return [
                Choice(chance, f"{side} rebound", dict(
                    here, kind="play", side=side, detail={"type": type_, "possession": side}
                ))
                for side, chance, type_ in (
                    (shooter, again, "Offensive Rebound"),
                    (OTHER[shooter], 1 - again, "Defensive Rebound"),
                )
            ]  # fmt: skip
        if side is None or (last is not None and last.kind == "period_start"):
            return [
                Choice(0.5, f"{side} open", dict(
                    here, kind="play", side=side, detail={"type": "Jumpball", "possession": side}
                ))
                for side in SIDES
            ]  # fmt: skip
        attack, other, found = self.attacks[side], OTHER[side], []
        late = fsum(p for t, p in self.times.items() if t >= state.clock)
        for t, often in self.times.items():
            if t >= state.clock:
                continue
            here = dict(period=period, clock=state.clock - t, side=side)
            for chance, label, more in (
                (attack.two, "two", dict(kind="score", points=2, detail={"possession": other})),
                (attack.three, "three", dict(kind="score", points=3, detail={"possession": other})),
                (attack.missed, "miss", dict(kind="attempt", detail={"possession": None})),
                (attack.lost, "turnover", dict(kind="turnover", detail={"possession": other})),
            ):
                if chance > 0:
                    found.append(Choice(often * chance, f"{side} {label}", {**here, **more}))
        if late > 0:
            found.append(Choice(late, "the period ends", dict(kind="period_end", period=period,
                                                              clock=0)))  # fmt: skip
        return found

    def _lead(self, clock: float, opens: tuple[float, float]) -> np.ndarray:
        """The chance of each change in the lead from here to the end of the period.

        Whole seconds played are followed one by one, with who has the
        ball. The middle of the array is no change.

        No try is shorter than the shortest of ``times``, so the seconds
        of one such stretch add nothing to one another and are taken
        together, while the last seconds, from which a try can outlast
        the period, are taken one by one. Each chance is added in the
        same order as one second at a time would add it, so the answer
        is the same to the last bit.
        """
        key = clock, opens
        if key in self._held:
            return self._held[key]
        times, step, end = list(self.times.items()), min(self.times), int(clock)
        most = 3 * (end // step + 1)
        size = 2 * most + 1
        held = np.zeros((2, end + 2, size))
        held[:, 0, most] = opens
        done = np.zeros(size)
        sides = [
            (a.lost + a.missed * (1 - a.again), a.missed * a.again, a.two, a.three)
            for a in (self.attacks[side] for side in SIDES)
        ]

        def go(i, rows, t, part, low, high):
            passed, kept, two, three = sides[i]
            theirs = held[1 - i, rows.start + t : rows.stop + t]
            theirs[:, low:high] += passed * part
            held[i, rows.start + t : rows.stop + t, low:high] += kept * part
            for points, chance in ((2, two), (3, three)):
                by = points if i == 0 else -points
                # What would fall outside is nothing: those leads are out of reach.
                first, last = max(low + by, 0), min(high + by, size)
                theirs[:, first:last] += chance * part[:, first - by - low : last - by - low]

        # Every try from these seconds ends within the period.
        inside = min(max(0, ceil(clock - max(self.times))), end + 1)
        played = 0
        while played < inside:
            rows = slice(played, min(played + step, inside))
            # No lead is further from the middle than a three at every try so far.
            far = 3 * ((rows.stop - 1) // step + 1)
            low, high = max(most - far, 0), min(most + far + 1, size)
            # The latest second first, as one second at a time adds to a later one.
            for t, often in reversed(times):
                for i in (0, 1):
                    go(i, rows, t, often * held[i, rows, low:high], low, high)
            played = rows.stop
        for played in range(inside, end + 1):
            far = 3 * (played // step + 1)
            low, high = max(most - far, 0), min(most + far + 1, size)
            for i in (0, 1):
                here = held[i, played : played + 1, low:high]
                if not here.any():
                    continue
                for t, often in times:
                    part = often * here
                    if t >= clock - played:
                        done[low:high] += part[0]
                        continue
                    go(i, slice(played, played + 1), t, part, low, high)
        self._held[key] = done
        return done

    def law(self, state=None, last=None):
        """Every margin the game can end by. Periods after this one are alike and apart."""
        rules, even = self.rules, (0.5, 0.5)
        state = rules.initial() if state is None else state
        if rules.terminal(state):
            return Law.of(_ended(rules, state))
        parts, regular = [], len(rules.sport.periods)
        if state.phase == "live":
            # The side that had the ball when a period ended does not open the next for that.
            side = None if last is not None and last.kind == "period_start" else state.possession
            opens = even if side is None else (float(side == "home"), float(side == "away"))
            if last is not None and last.kind == "attempt" and SIMULATED in last.groups:
                again = self.attacks[last.side].again
                opens = (again, 1 - again) if last.side == "home" else (1 - again, again)
            parts.append(self._lead(state.clock, opens))
        first = state.period + 1
        parts += [self._lead(rules.length(n), even) for n in range(first, regular + 1)]
        chance: dict[int, float] = {state.lead: 1.0}
        for part in parts:
            chance = _add(chance, part)
        if chance.get(0):
            # An extra period is played until one is not level: its own chances, given that.
            extra = _add({0: 1.0}, self._lead(rules.length(regular + 1), even))
            level, open_ = chance.pop(0), 1 - extra.pop(0, 0.0)
            for margin, p in extra.items():
                chance[margin] = chance.get(margin, 0.0) + level * p / open_
        return _law(chance)

    def wins(self, state=None, last=None) -> float:
        """The home side's chance from here: ``law(state, last).wins()``, to rounding.

        Worked out once for every clock, lead and holder of the ball, and
        then only looked up. For a game followed action by action.
        """
        rules = self.rules
        state = rules.initial() if state is None else state
        if rules.terminal(state) or (
            last is not None and last.kind == "attempt" and SIMULATED in last.groups
        ):
            return self.law(state, last).wins()
        if self._ahead is None:
            self._ahead = self._looked()
        live, over = self._ahead
        regular, middle = len(rules.sport.periods), (over.shape[1] - 1) // 2
        lead = middle + max(-middle, min(middle, state.lead))
        period = min(state.period, regular + 1)
        if state.phase != "live":
            return float(over[period, lead])
        # A try is made only if it ends before the period, so part of a second counts as a whole.
        here = live[period][min(ceil(state.clock), len(live[period]) - 1)]
        if state.possession is None or (last is not None and last.kind == "period_start"):
            return float(here[:, lead].mean())
        return float(here[SIDES.index(state.possession), lead])

    def _looked(self) -> tuple[list, np.ndarray]:
        """The home side's chance by period, seconds left, who has the ball and the lead.

        And by the period just over and the lead. Worked back from the end.
        """
        rules, regular = self.rules, len(self.rules.sport.periods)
        leads = np.arange(-LEADS, LEADS + 1)
        extra = _add({0: 1.0}, self._lead(rules.length(regular + 1), (0.5, 0.5)))
        ahead = fsum(p for m, p in extra.items() if m > 0)
        ended = np.where(leads > 0, 1.0, 0.0)
        ended[LEADS] = ahead / (1 - extra.get(0, 0.0))
        # Where each score takes the lead, which past the last one kept stays there.
        to = {(way, points): np.clip(np.arange(len(leads)) + way * points, 0, len(leads) - 1)
              for way in (1, -1) for points in (2, 3)}  # fmt: skip
        over, live = np.zeros((regular + 2, len(leads))), [None] * (regular + 2)
        over[regular + 1] = over[regular] = ended
        for period in range(regular + 1, 0, -1):
            length = int(rules.length(period))
            table = np.zeros((length + 1, 2, len(leads)))
            for left in range(length + 1):
                for i, side in enumerate(SIDES):
                    attack, way, other = self.attacks[side], 1 - 2 * i, 1 - i
                    for t, often in self.times.items():
                        if t >= left:
                            table[left, i] += often * over[period]
                            continue
                        mine, theirs = table[left - t, i], table[left - t, other]
                        part = (attack.lost + attack.missed * (1 - attack.again)) * theirs
                        part += attack.missed * attack.again * mine
                        for points, chance in ((2, attack.two), (3, attack.three)):
                            part += chance * theirs[to[way, points]]
                        table[left, i] += often * part
            live[period] = table
            if period <= regular:
                over[period - 1] = table[length].mean(axis=0)
        return live, over

    def to_dict(self) -> dict:
        return {
            "policy": self.name,
            **{side: [a.two, a.three, a.lost, a.again] for side, a in sorted(self.attacks.items())},
            "times": [[t, p] for t, p in self.times.items()],
            "rules": described(self.rules),
            "note": self.note,
        }


def _add(chance: Mapping[int, float], part: np.ndarray) -> dict[int, float]:
    """The lead after a period, from the lead before it and the period's own change."""
    low, high, middle = min(chance), max(chance), len(part) // 2
    before = np.array([chance.get(m, 0.0) for m in range(low, high + 1)])
    whole = np.convolve(before, part)
    return {low - middle + i: float(p) for i, p in enumerate(whole) if p > 0}


def _ended(rules, state):
    from .season.snapshot import Result

    won = {"home": 1, "away": -1, None: 0}[rules.winner(state)]
    return Result(won, state.home, state.away)


class Points(Policy):
    """Tennis a point at a time, with one chance on each player's serve."""

    name = "points"
    assumptions = ("each point is independent of every other, with one chance on each serve",)

    def __init__(self, match: Match, *, note: str = "supplied"):
        self.match, self.rules, self.note = match, match.rules, note

    def choices(self, state, last):
        period = state.period if state.phase == "live" else state.period + 1
        serving = [state.possession] if state.possession else list(SIDES)
        return [
            Choice(chance / len(serving), f"{side} wins a point", dict(
                kind="score", period=period, side=side, points=1, detail={"possession": server}
            ))
            for server in serving
            for side, chance in (
                (server, self.match.on[server]), (OTHER[server], 1 - self.match.on[server])
            )
        ]  # fmt: skip

    def law(self, state=None, last=None):
        return Law.of(self.match.chance(state))

    def to_dict(self) -> dict:
        return {
            "policy": self.name,
            "on_serve": [self.match.on["home"], self.match.on["away"]],
            "rules": described(self.rules),
            "note": self.note,
        }


class Minutes(Policy):
    """Soccer a minute at a time, in each of which one side may score once.

    ``home`` and ``away`` are the goals each side scores on average in
    the minutes of normal time. Nothing here plays extra time, so it is
    for matches that may end level.
    """

    name = "minutes"
    assumptions = (
        "every minute has the same chances, whatever the score, with no more than one goal in it",
        "time added on has no goals of its own",
    )

    def __init__(self, home: float, away: float, *, rules=SOCCER_RULES, note: str = "supplied"):
        self.goals, self.rules, self.note = (float(home), float(away)), rules, note
        self.minutes = rules.sport.regulation / 60
        if not (min(self.goals) >= 0 and sum(self.goals) <= self.minutes):
            raise ValueError("give each side a number of goals that the minutes can hold")
        if not rules.sport.draws:
            raise Unsupported("a match that cannot end level needs extra time, which is not here")

    def _left(self, clock: float) -> list[tuple[float, float, float]]:
        """Each minute left: where the clock then stands, and each side's chance in it."""
        found = []
        while clock > 0:
            part = min(clock, 60.0)
            clock -= part
            found.append((clock, *(g / self.minutes * part / 60 for g in self.goals)))
        return found

    def choices(self, state, last):
        period, regular = state.period, len(self.rules.sport.periods)
        if state.phase != "live":
            if state.phase == "break" and period >= regular:
                return [Choice(1.0, "the match ends", dict(kind="end", period=period))]
            return [Choice(1.0, "a half starts", dict(kind="period_start", period=period + 1))]
        found, none = [], 1.0
        for clock, home, away in self._left(state.clock):
            for side, chance in (("home", home), ("away", away)):
                if chance > 0:
                    found.append(Choice(none * chance, f"{side} goal", dict(
                        kind="score", period=period, clock=clock, side=side, points=1,
                        detail={"possession": OTHER[side]},
                    )))  # fmt: skip
            none *= 1 - home - away
        found.append(Choice(1 - fsum(c.chance for c in found), "the half ends",
                            dict(kind="period_end", period=period, clock=0)))  # fmt: skip
        return found

    def law(self, state=None, last=None):
        rules = self.rules
        state = rules.initial() if state is None else state
        if rules.terminal(state):
            return Law.of(_ended(rules, state))
        left = self._left(state.clock) if state.phase == "live" else []
        for period in range(state.period + 1, len(rules.sport.periods) + 1):
            left += self._left(rules.length(period))
        chance = np.zeros((len(left) + 1, len(left) + 1))
        chance[0, 0] = 1.0
        for _, home, away in left:
            later = (1 - home - away) * chance
            later[1:] += home * chance[:-1]
            later[:, 1:] += away * chance[:, :-1]
            chance = later
        one, two = (held.ravel() for held in np.indices(chance.shape))
        keep = chance.ravel() > 0
        one, two, held = one[keep] + state.home, two[keep] + state.away, chance.ravel()[keep]
        order = np.lexsort((one, one - two))
        one, two, held = one[order], two[order], held[order]
        return Law(np.sign(one - two), held / held.sum(), one, two)

    def to_dict(self) -> dict:
        return {
            "policy": self.name,
            "goals": list(self.goals),
            "rules": described(self.rules),
            "note": self.note,
        }


__all__ = [
    "Attack", "Choice", "Minutes", "Points", "Policy", "Possessions", "Prospect", "Step",
    "Trajectory", "mix", "play", "play_to", "prospects",
]  # fmt: skip
