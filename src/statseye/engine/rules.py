"""Rules that turn actions into state for sports played in timed periods, and the registry of rules."""

from dataclasses import dataclass, fields, replace

from .grammar import (
    SIDES,
    Action,
    Illegal,
    SportRules,
    State,
    first_final,
    first_result,
    timed_final,
    timed_result,
)
from .soccer import SOCCER_RULES, SoccerRules, soccer
from .sports import BASKETBALL, FOOTBALL, Sport
from .tennis import TENNIS_RULES, TennisRules, tennis


@dataclass(frozen=True, slots=True)
class ClockRules:
    """A sport of timed periods with extra periods while the score is level.

    ``scores`` are the point values one score may carry. ``overtime`` is
    the longest an extra period lasts. ``tracked`` names the details that
    become part of the state, each holding its latest value.
    """

    sport: Sport
    scores: frozenset[int]
    overtime: float
    tracked: tuple[str, ...] = ()

    def initial(self) -> State:
        return State()

    def terminal(self, state: State) -> bool:
        return state.phase == "final"

    def complete(self, state: State) -> bool:
        # A game of timed periods has no early end in this grammar.
        return state.phase == "final"

    def winner(self, state: State) -> str | None:
        if state.phase != "final" or state.home == state.away:
            return None
        return "home" if state.home > state.away else "away"

    def valid_final(self, state, home: int, away: int, *, regulation: bool = False) -> bool:
        """A score never falls, and only regulation or a sport with draws may end level."""
        return timed_final(self.sport, state, home, away, regulation=regulation)

    def valid_result(
        self, state, result, home=None, away=None, *, regulation: bool = False
    ) -> bool:
        return timed_result(self.sport, state, result, home, away, regulation=regulation)

    def length(self, period: int) -> float:
        regular = self.sport.periods
        return float(regular[period - 1]) if period <= len(regular) else float(self.overtime)

    def elapsed(self, state: State) -> float:
        regular = self.sport.periods
        done = state.period - 1 if state.phase == "live" else state.period
        played = float(sum(regular[: max(done, 0)]))
        if state.phase == "live" and state.period <= len(regular) and state.clock is not None:
            played += self.length(state.period) - state.clock
        return min(played, float(self.sport.regulation))

    def legal(self, state: State, action: Action) -> str | None:
        if state.phase == "final":
            return "the event has ended"
        if action.sequence <= state.sequence:
            return f"out of order after #{state.sequence}"
        kind, regular = action.kind, len(self.sport.periods)
        if kind == "period_start":
            if state.phase == "live":
                return f"period {state.period} has not ended"
            if action.period != state.period + 1:
                return f"period {state.period + 1} comes next, not {action.period}"
            if action.period > regular and state.home != state.away:
                return "an extra period needs a level score"
            return None
        if kind == "end":
            if state.phase != "break" or state.period < regular:
                return "regulation has not ended"
            if state.home == state.away and not self.sport.draws:
                return f"{self.sport.key} cannot end level"
            return None
        if state.phase != "live":
            return f"no period is being played ({state.phase})"
        if action.period != state.period:
            return f"period {state.period} is being played, not {action.period}"
        if action.clock is not None and action.clock > self.length(state.period):
            return f"{action.clock:g} seconds do not fit in period {state.period}"
        if kind == "score" and action.points not in self.scores:
            return f"no score in {self.sport.key} is worth {action.points}"
        holder = action.detail.get("possession")
        if holder is not None and holder not in SIDES:
            return "possession is home or away"
        return None

    def apply(self, state: State, action: Action) -> State:
        reason = self.legal(state, action)
        if reason is not None:
            raise Illegal(f"{action.event} #{action.sequence} {action.kind}: {reason}")
        step = dict(sequence=action.sequence, applied=state.applied + 1)
        if action.kind == "period_start":
            clock = self.length(action.period) if action.clock is None else action.clock
            return replace(
                state,
                phase="live",
                period=action.period,
                clock=float(clock),
                periods=(*state.periods, (0, 0)),
                **step,
            )
        if action.kind == "end":
            return replace(state, phase="final", **step)
        if action.kind == "period_end":
            return replace(state, phase="break", clock=0.0, **step)
        if action.clock is not None:
            step["clock"] = float(action.clock)
        if "possession" in action.detail:
            step["possession"] = action.detail["possession"]
        found = {k: action.detail[k] for k in self.tracked if k in action.detail}
        if found:
            step["extras"] = {**state.extras, **found}
        if action.kind == "score":
            home, away = state.periods[-1]
            if action.side == "home":
                step.update(home=state.home + action.points)
                home += action.points
            else:
                step.update(away=state.away + action.points)
                away += action.points
            step["periods"] = (*state.periods[:-1], (home, away))
        return replace(state, **step)


@dataclass(frozen=True, slots=True)
class FirstTo:
    """Which final scores can happen where a contest is over once one side has won ``need``.

    Such as sets of volleyball, frames of snooker or maps of a video
    game. Pass it as ``rules`` to ``Contests``. It is no more than that:
    it reads no actions, so it is not for ``Engine.register``. It does
    not fit a tie of teams that plays every match out once it is won.
    """

    sport: Sport
    need: int

    def __post_init__(self):
        if self.sport.clock or self.sport.draws:
            raise ValueError(
                f"{self.sport.key} has a clock or draws, so it is not first to a number"
            )
        if type(self.need) is not int or self.need < 1:
            raise ValueError("what wins is a whole number from one up")
        most, longest = len(self.sport.periods), 2 * self.need - 1
        if most and longest > most:
            raise ValueError(
                f"first to {self.need} can take {longest}, and {self.sport.key} has {most}"
            )

    def valid_final(self, state, home: int, away: int, *, regulation: bool = False) -> bool:
        """One side has exactly what wins, and the other less."""
        return first_final(self.need, state, home, away)

    def valid_result(
        self, state, result, home=None, away=None, *, regulation: bool = False
    ) -> bool:
        return first_result(self.need, state, result, home, away)


BASKETBALL_RULES = ClockRules(BASKETBALL, frozenset({1, 2, 3}), overtime=300)
# A safety or a two-point try scores 2, a try returned by the defense 1 or 2.
FOOTBALL_RULES = ClockRules(
    FOOTBALL, frozenset({1, 2, 3, 6}), overtime=900, tracked=("down", "distance", "yardline")
)
RULES: dict[str, SportRules] = {
    rules.sport.key: rules
    for rules in (BASKETBALL_RULES, FOOTBALL_RULES, SOCCER_RULES, TENNIS_RULES)
}


def default_rules(sport: Sport) -> SportRules | None:
    """The rules a sport is played by when none were named, or None when that is not known.

    The registered rules serve a sport of their own format. Tennis of
    another length gets tennis rules of that length: which final scores
    can happen depends on the number of sets alone. Soccer that must
    have a winner gets none here, since whether extra time is played
    before the kicks is the competition's to say: name ``soccer(...)``.
    """
    known = RULES.get(sport.key)
    if known is not None and known.sport.structure == sport.structure:
        return known
    if sport.key == TENNIS_RULES.sport.key and not sport.clock and len(sport.periods) % 2:
        return TennisRules(sport)
    return None


def described(rules: SportRules) -> dict:
    """Everything a set of rules holds, as plain data, for the name of what is played by them."""

    def plain(value):
        if isinstance(value, Sport):
            return [value.key, plain(value.structure)]
        if isinstance(value, (frozenset, set)):
            return sorted(plain(v) for v in value)
        if isinstance(value, (tuple, list)):
            return [plain(v) for v in value]
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        raise TypeError(f"{type(value).__name__} in {type(rules).__name__} has no plain form")

    return {
        "rules": type(rules).__name__,
        **{f.name: plain(getattr(rules, f.name)) for f in fields(rules)},
    }


def rules_for(sport: Sport | str) -> SportRules:
    """The registered rules for a sport. Tennis gets best of three tiebreak sets."""
    key = sport if isinstance(sport, str) else sport.key
    if key not in RULES:
        raise KeyError(f"no event rules for {key}. Defined: {sorted(RULES)}")
    return RULES[key]


__all__ = [
    "BASKETBALL_RULES",
    "FOOTBALL_RULES",
    "RULES",
    "SOCCER_RULES",
    "TENNIS_RULES",
    "ClockRules",
    "FirstTo",
    "SoccerRules",
    "TennisRules",
    "described",
    "rules_for",
    "soccer",
    "tennis",
]
