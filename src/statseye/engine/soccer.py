"""Soccer as actions: two halves, extra time where a format has it, and kicks from the mark.

The shared state holds a soccer match with nothing added to its shape:

| Shared state | In soccer |
| --- | --- |
| ``home``, ``away`` | goals, own goals counted for the side they went to |
| ``period`` | 1 and 2 are the halves, then each half of extra time, then the kicks |
| ``clock`` | seconds left of the period's set length, 0 through added time |
| ``periods`` | goals by period |
| ``extras["dismissed"]`` | players sent off so far, home then away |
| ``extras["kicks"]`` | each side's kicks from the mark taken and scored |

A half runs past its set length for as long as the referee adds. The
clock is the time left of the set length, so it stands at 0 through
added time and a goal scored then counts before the half's end. An
action may carry the seconds actually played in ``detail["second"]``.

Kicks from the mark decide who goes through and are not goals. A kick
is an ``attempt`` that says whether it was ``scored``, and the score
of a match settled that way stays level.

Not followed: the number of substitutions a side may make, which has
changed by year and competition; two-legged ties and away goals; a
golden or silver goal; and a match abandoned or awarded.
"""

from dataclasses import dataclass, replace

from .grammar import SIDES, Action, Illegal, State, timed_final, timed_result, whole
from .sports import SOCCER, Sport

OTHER = {"home": "away", "away": "home"}


def decided(home, away, best: int = 5) -> bool:
    """Whether kicks from the mark are settled, from each side's (taken, scored).

    A side has won once it leads by more than the other can still
    score. In the first ``best`` kicks each, a side has the rest of
    those left. After that the sides go kick for kick, and the only
    kick left is the one that brings them level in number.
    """
    (home_taken, home_scored), (away_taken, away_scored) = home, away
    if home_taken >= best and away_taken >= best:
        home_left = max(away_taken - home_taken, 0)
        away_left = max(home_taken - away_taken, 0)
    else:
        home_left, away_left = max(best - home_taken, 0), max(best - away_taken, 0)
    return home_scored > away_scored + away_left or away_scored > home_scored + home_left


@dataclass(frozen=True, slots=True)
class SoccerRules:
    """Soccer of one format.

    ``extra`` are the lengths of the periods played when regulation
    ends level, all of them whatever happens in the first. ``shootout``
    says kicks from the mark follow while it is still level, in a first
    run of ``kicks`` each. A league match has neither and may end
    level. A sport that says there are no draws needs one or the other
    to end at all from a level score.
    """

    sport: Sport = SOCCER
    extra: tuple[int, ...] = ()
    shootout: bool = False
    kicks: int = 5

    def __post_init__(self):
        if self.sport.key != SOCCER.key or not self.sport.clock:
            raise ValueError("soccer rules are for soccer, which has a clock")
        if self.sport.draws and (self.extra or self.shootout):
            raise ValueError("a format that plays on from a level score has no draws")
        if any(type(length) is not int or length <= 0 for length in self.extra):
            raise ValueError("an extra period lasts a whole number of seconds")
        if type(self.kicks) is not int or self.kicks < 1:
            raise ValueError("each side takes at least one kick")

    @property
    def last(self) -> int:
        """The last period with a clock."""
        return len(self.sport.periods) + len(self.extra)

    @property
    def mark(self) -> int | None:
        """The period in which kicks from the mark are taken, or None when there are none."""
        return self.last + 1 if self.shootout else None

    def initial(self) -> State:
        return State()

    def terminal(self, state: State) -> bool:
        return state.phase == "final"

    def complete(self, state: State) -> bool:
        # A match abandoned is not in this grammar.
        return state.phase == "final"

    def winner(self, state: State) -> str | None:
        if state.phase != "final":
            return None
        if state.home != state.away:
            return "home" if state.home > state.away else "away"
        taken = state.extras.get("kicks")
        if taken is None or taken["home"][1] == taken["away"][1]:
            return None
        return "home" if taken["home"][1] > taken["away"][1] else "away"

    def valid_final(self, state, home: int, away: int, *, regulation: bool = False) -> bool:
        """A score never falls. It ends level in a league, or where kicks then decide."""
        if home == away and self.shootout and whole(home):
            return timed_final(self.sport, state, home, away, regulation=True)
        return timed_final(self.sport, state, home, away, regulation=regulation)

    def valid_result(
        self, state, result, home=None, away=None, *, regulation: bool = False
    ) -> bool:
        """The side ahead has won. Level, it is a draw in a league and either side's on kicks."""
        level = home is not None and home == away
        if level and self.shootout and result in (-1, 1):
            return True
        return timed_result(self.sport, state, result, home, away, regulation=regulation)

    def length(self, period: int) -> float:
        regular = self.sport.periods
        if period <= len(regular):
            return float(regular[period - 1])
        if period <= self.last:
            return float(self.extra[period - len(regular) - 1])
        return 0.0

    def elapsed(self, state: State) -> float:
        regular = self.sport.periods
        done = state.period - 1 if state.phase == "live" else state.period
        played = float(sum(regular[: max(done, 0)]))
        # Extra time is not regulation. Within a half the clock stops at 0, so added
        # time never takes this past the half's length.
        if state.phase == "live" and state.period <= len(regular) and state.clock is not None:
            played += self.length(state.period) - state.clock
        return played

    def _taken(self, state: State) -> dict:
        return state.extras.get("kicks") or {"home": (0, 0), "away": (0, 0)}

    def _settled(self, state: State) -> bool:
        taken = self._taken(state)
        return decided(taken["home"], taken["away"], self.kicks)

    def legal(self, state: State, action: Action) -> str | None:
        if state.phase == "final":
            return "the event has ended"
        if action.sequence <= state.sequence:
            return f"out of order after #{state.sequence}"
        kind, regular = action.kind, len(self.sport.periods)
        level = state.home == state.away
        if kind == "period_start":
            if state.phase == "live":
                return f"period {state.period} has not ended"
            if action.period != state.period + 1:
                return f"period {state.period + 1} comes next, not {action.period}"
            if action.period <= regular:
                return None
            if action.period > (self.mark or self.last):
                return f"this format has no period {action.period}"
            if action.period == regular + 1 or action.period == self.mark:
                # The later periods of extra time are played whatever the first brought.
                if not level:
                    return "play goes on after regulation only while the score is level"
            return None
        if kind == "end":
            if state.phase != "break" or state.period < regular:
                return "regulation has not ended"
            if regular < state.period < self.last:
                return "extra time is played to its end"
            if state.period == self.mark or not level or self.sport.draws:
                return None
            if state.period < self.last:
                return "extra time comes next"
            if self.shootout:
                return "kicks from the mark come next"
            return "soccer of this format cannot end level"
        if state.phase != "live":
            return f"no period is being played ({state.phase})"
        if action.period != state.period:
            return f"period {state.period} is being played, not {action.period}"
        if state.period == self.mark:
            return self._kick(state, action)
        if action.clock is not None and action.clock > self.length(state.period):
            return f"{action.clock:g} seconds do not fit in period {state.period}"
        if kind == "score" and action.points != 1:
            return "a goal counts 1"
        if action.detail.get("sent_off") and action.side not in SIDES:
            return "a sending off names a side"
        holder = action.detail.get("possession")
        if holder is not None and holder not in SIDES:
            return "possession is home or away"
        return None

    def _kick(self, state: State, action: Action) -> str | None:
        """What may happen while kicks from the mark are taken."""
        settled = self._settled(state)
        if action.kind == "period_end":
            return None if settled else "the kicks are not decided"
        if action.kind == "score":
            return "a kick from the mark is an attempt, and the score stays as it was"
        if action.kind != "attempt":
            return None
        if action.side not in SIDES or type(action.detail.get("scored")) is not bool:
            return "a kick from the mark names its side and says whether it was scored"
        if settled:
            return "the kicks are decided"
        taken = self._taken(state)
        if taken[action.side][0] > taken[OTHER[action.side]][0]:
            return f"{action.side} would be two kicks ahead of {OTHER[action.side]}"
        return None

    def apply(self, state: State, action: Action) -> State:
        reason = self.legal(state, action)
        if reason is not None:
            raise Illegal(f"{action.event} #{action.sequence} {action.kind}: {reason}")
        step = dict(sequence=action.sequence, applied=state.applied + 1)
        if action.kind == "period_start":
            if action.period == self.mark:
                clock = None
            else:
                length = self.length(action.period)
                clock = length if action.clock is None else float(action.clock)
            return replace(
                state,
                phase="live",
                period=action.period,
                clock=clock,
                periods=(*state.periods, (0, 0)),
                **step,
            )
        if action.kind == "end":
            return replace(state, phase="final", **step)
        if action.kind == "period_end":
            clock = None if state.period == self.mark else 0.0
            return replace(state, phase="break", clock=clock, **step)
        extras = dict(state.extras)
        if state.period == self.mark:
            if action.kind == "attempt":
                taken = dict(self._taken(state))
                kicks, scored = taken[action.side]
                taken[action.side] = (kicks + 1, scored + action.detail["scored"])
                extras["kicks"] = taken
            return replace(state, extras=extras, **step)
        if action.clock is not None:
            step["clock"] = float(action.clock)
        if "possession" in action.detail:
            step["possession"] = action.detail["possession"]
        if action.detail.get("sent_off"):
            home, away = state.extras.get("dismissed", (0, 0))
            extras["dismissed"] = (
                home + (action.side == "home"),
                away + (action.side == "away"),
            )
        if action.kind == "score":
            home, away = state.periods[-1]
            if action.side == "home":
                step.update(home=state.home + 1)
                home += 1
            else:
                step.update(away=state.away + 1)
                away += 1
            step["periods"] = (*state.periods[:-1], (home, away))
        return replace(state, extras=extras, **step)


SOCCER_RULES = SoccerRules()
"""A league match: two halves, and a level score is a draw."""
KNOCKOUT = replace(SOCCER, draws=False)
"""Soccer that must have a winner. The score may still end level, and kicks decide."""


def soccer(
    *, extra: tuple[int, ...] = (900, 900), shootout: bool = True, kicks: int = 5
) -> SoccerRules:
    """Rules for a match that must have a winner.

    Two halves of extra time and then kicks from the mark by default.
    ``soccer(extra=())`` goes straight to the kicks.
    """
    return SoccerRules(KNOCKOUT, tuple(extra), shootout, kicks)


__all__ = ["KNOCKOUT", "SOCCER_RULES", "SoccerRules", "decided", "soccer"]
