"""What an action means in any sport: exposure, attempts, conversions, control and outcome.

A translator keeps each sport's own words in an action's ``detail``.
This module reads them onto six ideas that mean the same everywhere:

| Idea | Question it answers |
| --- | --- |
| opportunity | does this belong to the try at scoring already under way, or open the next |
| exposure | how much play passed since the action before it |
| attempt | was it a try to score |
| conversion | did that try succeed |
| control | who had the ball, and who has it after |
| outcome | how it left things: scored, missed, lost, won, stopped |

A ``Reading`` says only what its own action shows. What an action does
not show stays None, and the action and its detail stay beside it, so
nothing a sport has of its own is lost. ``units`` puts readings together
into possessions, drives, sequences and service games.

A reading is derived like a score is. It is never stored, it changes no
action, and no forecast depends on it.
"""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

from .grammar import SIDES, Action, SportRules, State, _walk

LOOSE = "loose"
"""Neither side has the ball for certain: a missed shot in the air, a jump ball."""
OUTCOMES = ("scored", "missed", "lost", "won", "stopped")
OTHER = {"home": "away", "away": "home"}


@dataclass(frozen=True, slots=True)
class Reading:
    """One action in the shared terms."""

    action: Action
    state: State
    """The event after the action."""
    exposure: float
    """Play since the accepted action before it, in ``measure``."""
    attempt: bool = False
    converted: bool | None = None
    """Whether the attempt succeeded. None for anything that is not one."""
    control: str | None = None
    """The side the action shows to have had the ball, or to have served."""
    after: str | None = None
    """The side that has it next, ``loose``, or None when the action does not say."""
    outcome: str | None = None
    continues: bool = False
    """It belongs to the opportunity before it, however that one seemed to end."""
    by_rule: bool = False
    """``after`` follows from the rules and not from the source: a scored-on side restarts."""

    @property
    def changed(self) -> bool:
        """Whether the ball went from one side to the other on this action."""
        return self.control in SIDES and self.after == OTHER[self.control]

    def to_dict(self) -> dict:
        return {
            "sequence": self.action.sequence,
            "kind": self.action.kind,
            "side": self.action.side,
            "points": self.action.points,
            "exposure": self.exposure,
            "attempt": self.attempt,
            "converted": self.converted,
            "control": self.control,
            "after": self.after,
            "outcome": self.outcome,
            "continues": self.continues,
            "by_rule": self.by_rule,
            "detail": dict(self.action.detail),
        }


def _free_throw(type_: str) -> tuple[int, int] | None:
    """Which free throw of how many, from a source's words. None when it does not say."""
    words = type_.replace("-", " ").split()
    if "of" in words:
        at = words.index("of")
        if 0 < at < len(words) - 1 and words[at - 1].isdigit() and words[at + 1].isdigit():
            return int(words[at - 1]), int(words[at + 1])
    return None


def basketball(action: Action, before: State, after: State) -> dict:
    """Shots, free throws, rebounds, turnovers and jump balls.

    After a basket the other side inbounds. After the last free throw of
    a trip it does too, or the ball is loose. A flagrant foul's shots
    leave the ball with the side that shot them. A technical foul's
    shots say nothing of who has it.
    """
    type_, side = str(action.detail.get("type") or ""), action.side
    if action.kind in ("score", "attempt"):
        made = action.kind == "score"
        said = dict(attempt=True, converted=made, outcome="scored" if made else "missed")
        if type_.startswith("Free Throw") or action.detail.get("free_throw"):
            if "Technical" in type_ or action.detail.get("technical"):
                return said
            said.update(control=side, continues=True, by_rule=True)
            trip = _free_throw(type_)
            if "Flagrant" in type_ or (trip and trip[0] < trip[1]):
                return said | dict(after=side)
            return said | dict(after=OTHER[side] if made else LOOSE, by_rule=made)
        return said | dict(control=side, after=OTHER[side] if made else LOOSE, by_rule=made)
    if action.kind == "turnover" and side:
        return dict(control=side, after=OTHER[side], outcome="lost")
    if "Rebound" in type_ and side:
        return dict(after=side, outcome="won")
    if type_.replace(" ", "").lower() == "jumpball":
        return dict(after=LOOSE)
    if action.kind == "stoppage":
        return dict(outcome="stopped")
    return {}


def football(action: Action, before: State, after: State) -> dict:
    """Plays from scrimmage, kicks and tries. The source says who had the ball on each."""
    type_, holder = str(action.detail.get("type") or ""), action.detail.get("possession")
    if type_ == "kickoff" and action.kind != "score":
        # The source names the side that receives as the one with the ball.
        return dict(after=holder, outcome="won")
    # A try after a touchdown has no down, nor has a penalty on one. Both belong to the
    # drive that brought it.
    later = holder is not None and "down" not in action.detail and type_ != "punt"
    said: dict = dict(control=holder, continues=later)
    if action.kind == "score":
        own = action.side == holder
        kick = type_ in ("field_goal", "extra_point")
        return said | dict(
            attempt=own,
            converted=True if own else None,
            outcome="scored" if own else "lost",
            after=OTHER[action.side] if kick and not later else None,
            by_rule=kick and not later,
        )
    if action.kind == "attempt":
        return said | dict(attempt=True, converted=False, outcome="missed")
    if action.kind == "stoppage":
        # A marker or a timeout. It can name a side without saying it ran a play.
        return dict(outcome="stopped")
    return said


SOCCER_CONTROL = ("Pass", "Free Kick", "Shot")
"""Soccer events that only the side with the ball makes. A duel or a touch can be either's."""


def soccer(action: Action, before: State, after: State) -> dict:
    """Passes, restarts, shots and the stoppages that end a spell with the ball."""
    type_, side = str(action.detail.get("type") or ""), action.side
    if action.kind == "score":
        own = not action.detail.get("own_goal")
        return dict(
            attempt=own,
            converted=True if own else None,
            # An own goal goes against the side that touched it last, not the side with the ball.
            control=side if own else None,
            outcome="scored",
            after=OTHER[side],
            by_rule=True,
        )
    if action.kind == "attempt":
        scored = action.detail.get("scored")
        return dict(
            attempt=True,
            converted=bool(scored),
            control=side,
            outcome="scored" if scored else "missed",
            after=LOOSE,
        )
    if action.kind == "turnover" and side:
        return dict(control=side, after=OTHER[side], outcome="lost")
    if action.kind == "foul" and side:
        # The foul is the side's that gave it away, with or without the ball.
        return dict(after=OTHER[side], outcome="stopped")
    if action.kind == "stoppage":
        return dict(after=LOOSE, outcome="stopped")
    if type_ in SOCCER_CONTROL and side:
        return dict(control=side)
    return {}


def tennis(action: Action, before: State, after: State) -> dict:
    """Points. Each is a try for both sides, so it is the server's that is read."""
    if action.kind != "score":
        return dict(outcome="stopped") if action.kind == "end" else {}
    server = before.possession or action.detail.get("possession")
    held = server is not None and action.side == server
    return dict(
        attempt=True,
        converted=None if server is None else held,
        control=server,
        after=after.possession,
        outcome="scored",
        by_rule=True,
    )


def general(action: Action, before: State, after: State) -> dict:
    """Any other sport of a ball, by the kinds of action every sport shares.

    A side that scores or tries had the ball. A score gives it to the other side, unless the detail
    says ``keeps``, and a try that failed leaves it with nobody. A turnover, or a foul, names the
    side that gave it away. A ``play`` with ``control`` in its detail shows that its side has it.
    """
    side = action.side
    if action.kind == "score":
        keeps = bool(action.detail.get("keeps"))
        return dict(attempt=True, converted=True, control=side, outcome="scored",
                    after=side if keeps else OTHER[side], by_rule=True)  # fmt: skip
    if action.kind == "attempt" and side:
        return dict(attempt=True, converted=False, control=side, outcome="missed", after=LOOSE)
    if action.kind == "turnover" and side:
        return dict(control=side, after=OTHER[side], outcome="lost")
    if action.kind == "foul" and side:
        return dict(after=OTHER[side], outcome="stopped")
    if action.kind == "stoppage":
        return dict(after=LOOSE, outcome="stopped")
    if action.kind == "play" and side and action.detail.get("control"):
        return dict(control=side)
    return {}


READERS: dict[str, Callable[[Action, State, State], dict]] = {
    "basketball": basketball,
    "american-football": football,
    "soccer": soccer,
    "tennis": tennis,
}


def measure(rules: SportRules) -> str:
    """What exposure is counted in: seconds of play, or points where there is no clock."""
    return "seconds" if rules.sport.clock else "points"


class _Clock:
    """Play passed so far, followed through an event's states."""

    def __init__(self, rules: SportRules):
        self.rules, self.total, self.left = rules, 0.0, None

    def step(self, action: Action, state: State) -> float:
        """Play since the last action. A clock that steps back a second undoes no play."""
        if not self.rules.sport.clock:
            return 1.0 if action.kind == "score" else 0.0
        if action.kind == "period_start":
            extra = action.period > len(self.rules.sport.periods)
            # Football's overtime has been 15 and 10 minutes. Its kickoff shows which.
            unsure = extra and action.clock is None and self.rules.sport.key == "american-football"
            self.left = None if unsure else state.clock
            return 0.0
        now = 0.0 if state.phase == "break" else state.clock
        if now is None or action.kind == "end":
            return 0.0
        if self.left is None:
            self.left = now
        gone = max(self.left - now, 0.0)
        self.left = min(self.left, now)
        return gone


def readings(
    rules: SportRules, actions: Iterable[Action], *, cutoff: datetime | None = None
) -> Iterator[Reading]:
    """Every accepted action in the shared terms, in order, as held at a cutoff.

    An action the rules do not allow is passed over. A sport without a
    reader raises ``ValueError``: nothing is read from its details by
    guessing.
    """
    key = rules.sport.key
    if key not in READERS:
        raise ValueError(
            f"no reader for {key}. Defined: {sorted(READERS)}. Name one with units.define"
        )
    reader, before, clock = READERS[key], rules.initial(), _Clock(rules)
    for action, state, accepted in _walk(rules, actions, cutoff, False):
        if not accepted:
            before = state
            continue
        yield Reading(action, state, clock.step(action, state), **reader(action, before, state))
        before = state


__all__ = ["LOOSE", "OUTCOMES", "READERS", "Reading", "general", "measure", "readings"]
