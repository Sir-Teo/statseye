"""Rules that turn points into a tennis match: games, sets and the match, with no clock.

Tennis is scored in levels. A point belongs to a game, a game to a set
and a set to the match, and each level ends when the one below says so.
So the only scoring action is a point: a ``score`` worth 1 for the side
that won it. The rules derive every game, tiebreak, set and the end of
the match from the points alone, and who serves each one.

How this maps onto the shared state:

| State | In tennis |
|---|---|
| ``home``, ``away`` | sets won |
| ``periods`` | games in each set, the one being played included |
| ``period`` | the set being played, or the last one played |
| ``phase`` | ``live`` in a set, ``break`` between sets, ``final`` |
| ``possession`` | who serves the next point, once anything has said who served |
| ``clock`` | always None |
| ``extras`` | points in the game, tiebreaks played, and how an early end came |

Progress is counted in sets completed, so the moments of a match are the
ends of its sets. A match that ran its course has its final score at
every later moment: a match won in two sets stands at 2-0 at the end of
a third that was never played. A match that ended early has none.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from .grammar import SIDES, Action, Illegal, State, whole
from .sports import TENNIS, TENNIS_FIVE, Sport

ENDINGS = ("retired", "walkover", "default")
"""How a match can end before its last point. ``side`` names who could not go on."""
SAME = "same"
CALLS = ("0", "15", "30", "40")


def _other(side: str | None) -> str | None:
    return None if side is None else SIDES[1 - SIDES.index(side)]


@dataclass(frozen=True, slots=True)
class TennisRules:
    """One scoring format. The sport gives the number of sets, best of three or five.

    ``games`` win a set, two clear. ``tiebreak`` is the points that win a
    tiebreak, two clear, played when a set reaches ``games`` all. None
    plays every set out. ``final`` is the same figure for the deciding
    set when it differs, and ``final_at`` the games-all at which that
    set's tiebreak starts. ``decider`` replaces the deciding set by one
    tiebreak to that many points. With ``no_ad`` the point after deuce
    wins the game.
    """

    sport: Sport = TENNIS
    games: int = 6
    tiebreak: int | None = 7
    final: int | None | str = SAME
    final_at: int | None = None
    decider: int | None = None
    no_ad: bool = False

    def __post_init__(self):
        sets = len(self.sport.periods)
        if self.sport.clock or sets % 2 == 0:
            raise ValueError("tennis is played without a clock over an odd number of sets")
        counts = [self.games, self.tiebreak, self.final_at, self.decider]
        if self.final != SAME:
            counts.append(self.final)
        if any(v is not None and (type(v) is not int or v < 1) for v in counts):
            raise ValueError("games and points to win are positive whole numbers")
        if self.games < 2 or (self.final_at is not None and self.final_at < self.games):
            raise ValueError("a set needs two games or more, and its tiebreak cannot start earlier")

    @property
    def sets(self) -> int:
        """Sets that win the match."""
        return len(self.sport.periods) // 2 + 1

    def initial(self) -> State:
        return State(
            extras={"points": (0, 0), "tiebreak": 0, "tiebreaks": (), "opened": None, "ended": None}
        )

    def terminal(self, state: State) -> bool:
        return state.phase == "final"

    def complete(self, state: State) -> bool:
        return state.phase == "final" and state.extras["ended"] is None

    def winner(self, state: State) -> str | None:
        """Who won. A walkover has no winner: no match was played."""
        if state.phase != "final":
            return None
        ended = state.extras["ended"]
        if ended is None:
            return "home" if state.home > state.away else "away"
        return None if ended == "walkover" else _other(state.extras["out"])

    def valid_final(self, state, home: int, away: int, *, regulation: bool = False) -> bool:
        """One side has exactly the sets that win the match, and neither has lost any.

        This is the score of a match played to its end. One that ends
        early has a winner and no final score.
        """
        now = (state.home, state.away) if state else (0, 0)
        if not (whole(home) and whole(away)) or home < now[0] or away < now[1]:
            return False
        if max(now) >= self.sets:
            # Already won: no set is played after the last.
            return (home, away) == now
        return max(home, away) == self.sets and min(home, away) < self.sets

    def valid_result(
        self, state, result, home=None, away=None, *, regulation: bool = False
    ) -> bool:
        """A match has a winner, the one with more sets, and one already won keeps its winner."""
        if result not in (-1, 1):
            return False
        now = (state.home, state.away) if state else (0, 0)
        if max(now) >= self.sets and result != (1 if now[0] > now[1] else -1):
            return False
        if home is None or away is None:
            return True
        return result == (home > away) - (home < away)

    def elapsed(self, state: State) -> float:
        """Sets completed."""
        return float(state.home + state.away)

    def _breaker(self, number: int) -> tuple[int, int | None]:
        """The games-all at which a set's tiebreak starts, and the points that win it."""
        if number < len(self.sport.periods):
            return self.games, self.tiebreak
        target = self.tiebreak if self.final == SAME else self.final
        return self.final_at or self.games, target

    def _unplayed(self, state: State) -> bool:
        return not (state.home or state.away or any(map(any, state.periods))) and not any(
            state.extras["points"]
        )

    def legal(self, state: State, action: Action) -> str | None:
        if state.phase == "final":
            return "the event has ended"
        if action.sequence <= state.sequence:
            return f"out of order after #{state.sequence}"
        if action.clock is not None:
            return "tennis has no game clock"
        kind = action.kind
        playing = state.period if state.phase == "live" else state.period + 1
        server = action.detail.get("possession")
        if server is not None:
            if server not in SIDES:
                return "possession is home or away"
            if state.possession is not None and server != state.possession:
                return f"{state.possession} is serving, not {server}"
        if kind == "period_start":
            if state.phase == "live":
                return f"set {state.period} has not ended"
            if action.period != playing:
                return f"set {playing} comes next, not {action.period}"
            return None
        if kind == "period_end":
            return "a set ends with its last point"
        if kind == "end":
            reason = action.detail.get("reason")
            if reason not in ENDINGS:
                return (
                    "a match ends with its last point. An early end names a reason: "
                    + ", ".join(ENDINGS)
                )
            if action.side is None:
                return "an early end names the side that could not go on"
            if reason == "walkover" and not self._unplayed(state):
                return "a walkover comes before the first point"
            return None
        if action.period not in (playing, state.period):
            return f"set {playing} is being played, not {action.period}"
        if kind == "score":
            if action.period != playing:
                return f"set {playing} is being played, not {action.period}"
            if action.points != 1:
                return "a point is worth 1"
        return None

    def apply(self, state: State, action: Action) -> State:
        reason = self.legal(state, action)
        if reason is not None:
            raise Illegal(f"{action.event} #{action.sequence} {action.kind}: {reason}")
        step = dict(sequence=action.sequence, applied=state.applied + 1)
        server = action.detail.get("possession")
        if action.kind == "end":
            extras = {**state.extras, "ended": action.detail["reason"], "out": action.side}
            return replace(state, phase="final", extras=extras, **step)
        if action.kind == "period_start":
            return replace(self._open(state, server), **step)
        if action.kind != "score":
            if server is not None and state.possession is None:
                return replace(self._serving(state, server), **step)
            return replace(state, **step)
        if state.phase != "live":
            state = self._open(state, server)
        elif server is not None and state.possession is None:
            state = self._serving(state, server)
        return replace(self._point(state, action.side), **step)

    def _serving(self, state: State, server: str) -> State:
        """Take a server named for the first time, and who must have opened a tiebreak."""
        extras = state.extras
        if extras["tiebreak"]:
            played = sum(extras["points"])
            opened = server if ((played + 1) // 2) % 2 == 0 else _other(server)
            extras = {**extras, "opened": opened}
        return replace(state, possession=server, extras=extras)

    def _open(self, state: State, server: str | None) -> State:
        """Start the next set. The deciding one may be a single tiebreak."""
        number = state.period + 1
        serving = state.possession or server
        extras = {**state.extras, "points": (0, 0), "tiebreak": 0, "opened": None}
        if number == len(self.sport.periods) and self.decider:
            extras.update(tiebreak=self.decider, opened=serving)
        return replace(
            state,
            phase="live",
            period=number,
            periods=(*state.periods, (0, 0)),
            possession=serving,
            extras=extras,
        )

    def _point(self, state: State, side: str) -> State:
        """One point to a side, and every game, set and match it ends."""
        home = side == "home"
        extras = dict(state.extras)
        h, a = extras["points"]
        h, a = (h + 1, a) if home else (h, a + 1)
        mine, theirs = (h, a) if home else (a, h)
        target, server = extras["tiebreak"], state.possession
        if target:
            won = mine >= target and mine - theirs >= 2
        else:
            won = mine >= 4 and (self.no_ad or mine - theirs >= 2)
        if not won:
            extras["points"] = (h, a)
            if target and (h + a) % 2 == 1:
                # In a tiebreak the serve changes after the first point and every two after.
                server = _other(server)
            return replace(state, possession=server, extras=extras)
        number = state.period
        gh, ga = state.periods[-1]
        gh, ga = (gh + 1, ga) if home else (gh, ga + 1)
        extras["points"] = (0, 0)
        if target:
            extras["tiebreaks"] = (*extras["tiebreaks"], (number, h, a))
            # Whoever received the tiebreak's first point serves first in the next set.
            taken, server = True, _other(extras["opened"])
        else:
            most, least = max(gh, ga), min(gh, ga)
            taken, server = most >= self.games and most - least >= 2, _other(server)
            level, points = self._breaker(number)
            if not taken and gh == ga == level and points is not None:
                extras.update(tiebreak=points, opened=server)
        periods = (*state.periods[:-1], (gh, ga))
        if not taken:
            return replace(state, periods=periods, possession=server, extras=extras)
        extras.update(tiebreak=0, opened=None)
        sets_home, sets_away = state.home + home, state.away + (not home)
        over = max(sets_home, sets_away) == self.sets
        return replace(
            state,
            phase="final" if over else "break",
            home=sets_home,
            away=sets_away,
            periods=periods,
            possession=server,
            extras=extras,
        )

    def call(self, state: State) -> str:
        """The score as it is read out, home side first: sets by games, then the game."""
        played = state.periods
        breaks = {number: (h, a) for number, h, a in state.extras["tiebreaks"]}
        told = []
        for number, (h, a) in enumerate(played, 1):
            lost = min(breaks[number]) if number in breaks else None
            told.append(f"{h}-{a}" + (f"({lost})" if lost is not None else ""))
        text = " ".join(told) or "0-0"
        ended = state.extras["ended"]
        if ended is not None:
            return (
                f"{text}, {state.extras['out']} {ended}"
                if played
                else f"{ended}, {state.extras['out']}"
            )
        if state.phase != "live":
            return text
        h, a = state.extras["points"]
        if state.extras["tiebreak"]:
            return f"{text}, {h}-{a} in the tiebreak"
        if not (h or a):
            return text
        if h >= 3 and a >= 3:
            if h == a:
                return f"{text}, deuce"
            return f"{text}, advantage {'home' if h > a else 'away'}"
        return f"{text}, {CALLS[h]}-{CALLS[a]}"


TENNIS_RULES = TennisRules()
"""Best of three sets, a tiebreak to seven at six games all in each."""


def tennis(best_of: int = 3, **format) -> TennisRules:
    """Rules for a match of three or five sets. Name what differs from ``TENNIS_RULES``.

    ``tennis(5, final=10)`` is five sets with a tiebreak to ten in the
    fifth. ``tennis(5, final=None)`` plays the fifth set out.
    ``tennis(3, decider=10, no_ad=True)`` is a doubles format.
    """
    sports = {3: TENNIS, 5: TENNIS_FIVE}
    if best_of not in sports:
        raise ValueError("a match is the best of three or five sets")
    return TennisRules(sports[best_of], **format)


def levels(state: State) -> Mapping[str, object]:
    """A tennis state's levels by name: sets, games by set, the game's points, tiebreaks."""
    return {
        "sets": (state.home, state.away),
        "games": state.periods,
        "points": state.extras["points"],
        "tiebreak": bool(state.extras["tiebreak"]),
        "tiebreaks": state.extras["tiebreaks"],
        "server": state.possession,
        "ended": state.extras["ended"],
    }


__all__ = ["ENDINGS", "TENNIS_RULES", "TennisRules", "levels", "tennis"]
