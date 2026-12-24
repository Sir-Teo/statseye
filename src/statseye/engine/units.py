"""A game as a hierarchy: periods, then possessions, drives, sequences or service games.

Every unit is worked out from the same versioned actions a score is, so
a correction changes both together and units at a cutoff use what had
arrived by it.

| Sport | Levels below the game |
| --- | --- |
| basketball | period, possession |
| football | half, drive |
| soccer | period, sequence |
| tennis | set, game, point |
| any other with a clock | period, and what ``define`` names |

    told = units(BASKETBALL_RULES, actions)
    told.level("possession")[0].side, told.level("possession")[0].ended
    told.rates()["home"]["points per 100"]

A unit's points and play are the sum of its children's, and the game's
are its state's. ``check`` says so or lists what differs. Units follow
control of the ball as ``semantics`` reads it. Where the source shows
the ball with one side and then the other, with nothing to say how it
went, that is kept in ``faults`` and not explained away.
"""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime

from .future import EventKey
from .grammar import SIDES, Action, SportRules, State
from .semantics import LOOSE, OTHER, READERS, Reading, general, measure, readings

LEVELS = {
    "basketball": ("period", "possession"),
    "american-football": ("half", "drive"),
    "soccer": ("period", "sequence"),
    "tennis": ("set", "game", "point"),
}
OWN = frozenset(LEVELS)
"""The sports that have meanings of their own here, which nothing defines anew."""


def define(rules: SportRules, unit: str = "spell", *, read: Callable = general) -> None:
    """Follow control of the ball in another sport of timed periods, by its event rules.

    ``unit`` is what one side's time with the ball is called. ``read`` says what an action means:
    it is given the action and the state before and after it, and returns fields of ``Reading``. The
    general one goes by the shared kinds of action alone. After this ``units``, ``readings`` and
    ``Game.units`` work for the sport, in this process.
    """
    key = rules.sport.key
    if key in OWN:
        raise ValueError(f"{key} has units of its own")
    if not rules.sport.clock:
        raise ValueError(f"{key} has no clock, and its units would have to come from its rules")
    if not unit or unit in ("game", "period", "point"):
        raise ValueError(f"{unit!r} does not name a side's time with the ball")
    READERS[key], LEVELS[key] = read, ("period", unit)


@dataclass(frozen=True, slots=True)
class Unit:
    """One stretch of a game at one level, with what happened in it."""

    level: str
    number: int
    """Its place among the game's units of this level, from 1."""
    side: str | None
    """The side with the ball, or serving. None for a level that has none, or when never shown."""
    start: float
    end: float
    """In the game's measure: seconds of play, or points."""
    home: int
    away: int
    """What each side scored in it, whoever had the ball. In tennis, what each side won of the
    level below: points in a game, games in a set, sets in the match."""
    first: int
    last: int
    """The sequence numbers of its first and last actions. 0 and 0 when it holds none."""
    actions: int
    attempts: int
    conversions: int
    """The tries at scoring by its own side, and those that succeeded."""
    ended: str | None
    """How it ended. None while it goes on, or while nothing later shows that it is over."""
    acted: bool
    """Whether its side did anything with the ball that the source lists."""
    children: tuple["Unit", ...] = ()
    won: str | None = None
    """Who won it, for a point, game or set."""

    @property
    def exposure(self) -> float:
        return self.end - self.start

    @property
    def closed(self) -> bool:
        return self.ended is not None

    @property
    def points(self) -> int:
        """What its own side scored in it."""
        return {"home": self.home, "away": self.away}.get(self.side, 0)

    def to_dict(self) -> dict:
        return {
            "level": self.level,
            "number": self.number,
            "side": self.side,
            "start": self.start,
            "end": self.end,
            "home": self.home,
            "away": self.away,
            "first": self.first,
            "last": self.last,
            "actions": self.actions,
            "attempts": self.attempts,
            "conversions": self.conversions,
            "ended": self.ended,
            "acted": self.acted,
            "won": self.won,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass(frozen=True)
class Units:
    """One game's hierarchy, with what could not be followed."""

    event: EventKey
    game: Unit
    state: State
    levels: tuple[str, ...]
    measure: str
    """What ``start``, ``end`` and ``exposure`` count."""
    faults: tuple[tuple[int, str], ...] = ()
    """Where the source does not show how the ball changed sides, by sequence number."""

    @property
    def opportunity(self) -> str:
        """The level that says which side had the ball: possession, drive, sequence or game."""
        return self.levels[1]

    def level(self, name: str) -> tuple[Unit, ...]:
        """Every unit of one level, in order. The whole game is ``.game``."""
        if name not in self.levels:
            raise ValueError(f"the levels are {self.levels}")
        found = [self.game]
        for _ in range(self.levels.index(name) + 1):
            found = [c for unit in found for c in unit.children]
        return tuple(found)

    def check(self) -> list[str]:
        """Every place where the levels do not add up to each other or to the score. Best empty."""
        wrong = []

        def down(unit: Unit):
            kids = unit.children
            if not kids:
                return
            name = f"{unit.level} {unit.number}"
            for side in SIDES:
                total = sum(
                    getattr(k, side) if self.measure == "seconds" else k.won == side for k in kids
                )
                if total != getattr(unit, side):
                    wrong.append(
                        f"{name}: its parts have {total} for {side}, not {getattr(unit, side)}"
                    )
            if kids[0].start != unit.start or kids[-1].end != unit.end:
                wrong.append(f"{name}: its parts do not cover it")
            for a, b in zip(kids, kids[1:], strict=False):
                if a.end != b.start:
                    wrong.append(f"{name}: a gap after {a.level} {a.number}")
            if sum(k.actions for k in kids) != unit.actions:
                wrong.append(f"{name}: its parts hold another number of actions")
            for kid in kids:
                down(kid)

        down(self.game)
        if (self.game.home, self.game.away) != (self.state.home, self.state.away):
            wrong.append(f"the game has {self.game.home}-{self.game.away}, its state another score")
        for unit, score in zip(self.game.children, _parts(self), strict=False):
            if (unit.home, unit.away) != score:
                wrong.append(f"{unit.level} {unit.number} has {unit.home}-{unit.away}, not {score}")
        return wrong

    def rates(self, per: int = 100) -> dict[str, dict]:
        """Each side's scoring by the opportunity, which a fast game and a slow one share.

        In basketball every possession counts, as the league counts
        them, the one that lets a quarter run out too. Elsewhere only
        those in which the side did something do, so a football kick
        that is only received is no drive. In tennis the opportunities
        are service games and what is counted is holding them.
        """
        every = self.opportunity == "possession"
        own = [u for u in self.level(self.opportunity) if u.closed and (u.acted or every)]
        found = {}
        for side in SIDES:
            mine = [u for u in own if u.side == side]
            n, seconds = len(mine), sum(u.exposure for u in mine)
            row = {"opportunities": n, self.measure: seconds}
            if self.levels[-1] == "point":
                held = sum(u.won == side for u in mine)
                row |= {"held": held, "broken": n - held, "rate": held / n if n else None}
            else:
                points = sum(u.points for u in mine)
                tries, made = sum(u.attempts for u in mine), sum(u.conversions for u in mine)
                row |= {
                    "points": points,
                    f"points per {per}": per * points / n if n else None,
                    "attempts": tries,
                    "conversions": made,
                    "scored in": sum(u.points > 0 for u in mine) / n if n else None,
                    f"{self.measure} each": seconds / n if n else None,
                    "ended": dict(sorted(Counter(u.ended for u in mine).items())),
                }
            found[side] = row
        return found

    def to_dict(self) -> dict:
        return {
            "event": list(self.event),
            "measure": self.measure,
            "levels": list(self.levels),
            "game": self.game.to_dict(),
            "faults": [{"sequence": at, "reason": why} for at, why in self.faults],
        }


def _parts(told: Units) -> list[tuple[int, int]]:
    """The score of each part of the game as its state has it."""
    periods = list(told.state.periods)
    if told.levels[0] == "half":
        halves = [periods[0:2], periods[2:4], periods[4:]]
        return [(sum(h for h, _ in x), sum(a for _, a in x)) for x in halves if x]
    return periods


@dataclass
class _Open:
    """A unit being filled."""

    level: str
    side: str | None
    start: float
    home: int = 0
    away: int = 0
    first: int | None = None
    last: int = 0
    actions: int = 0
    attempts: int = 0
    conversions: int = 0
    acted: bool = False
    children: list = field(default_factory=list)
    over: tuple[str, float] | None = None
    """How it seems to have ended and the play up to then. It may yet go on."""

    def take(self, r: Reading):
        a = r.action
        self.first = a.sequence if self.first is None else self.first
        self.last = a.sequence
        self.actions += 1
        if a.kind == "score":
            if a.side == "home":
                self.home += a.points
            else:
                self.away += a.points
        if r.attempt and r.control == self.side and self.side is not None:
            self.attempts += 1
            self.conversions += bool(r.converted)

    def close(self, number: int, end: float, ended, *, children=(), won=None) -> Unit:
        return Unit(
            self.level, number, self.side, self.start, end, self.home, self.away,
            self.first or 0, self.last, self.actions, self.attempts, self.conversions,
            ended, self.acted, tuple(children), won,
        )  # fmt: skip


class _Follow:
    """Control of the ball through a game, one reading at a time."""

    def __init__(self, sport: str):
        self.sport = sport
        self.part_level, self.level = LEVELS[sport]
        self.parts: list[Unit] = []
        self.done: list[Unit] = []
        self.part: _Open | None = None
        self.unit: _Open | None = None
        self.faults: list[tuple[int, str]] = []
        self.now, self.count = 0.0, 0
        self.fouled: str | None = None
        self.why: str | None = None
        """What left the ball with nobody, until one side is seen to have it."""
        self.miss = False
        """Whether a miss is the last thing done with the ball, however many rebounds followed."""

    def step(self, r: Reading):
        kind = r.action.kind
        if kind == "period_start":
            # A football drive goes on from one quarter to the next, and between overtimes.
            if self.part_level == "period" or self.part is None or r.action.period in (3, 5):
                self._close_part("period end")
                self.part = _Open(self.part_level, None, self.now)
                self._begin(None, self.now)
        elif self.part is None:
            return  # The end of the event, after its last part was closed.
        before = self.now
        self.now += r.exposure
        if kind == "foul":
            self.fouled = r.action.side
        if kind not in ("period_start", "period_end", "end"):
            self._control(r, before)
        self.part.take(r)
        self.unit.take(r)
        if kind == "period_end" and self.part_level == "period":
            self._close_part("period end")

    def _begin(self, side, at):
        self.unit, self.why = _Open(self.level, side, at), None

    def _change(self, how: str, at: float, side):
        """The unit ends, and one for ``side`` begins where it left off."""
        self.count += 1
        self.done.append(self.unit.close(self.count, at, "scored" if how == "free throw" else how))
        self._begin(side, at)

    def _control(self, r: Reading, before: float):
        """Who has the ball for this action, and whether a new unit opens on it."""
        unit, side = self.unit, r.after if r.outcome == "won" else r.control
        if (
            r.outcome == "won"
            and self.why is None
            and not self.miss
            and "Rebound" in (r.action.detail.get("type") or "")
        ):
            # Sources list a rebound after a dead ball too. Nobody won the ball with it.
            side = None
        if side is None:
            pass
        elif r.continues and (self.sport == "american-football" or unit.side in (None, side)):
            # The rest of a trip to the line, or the try after a touchdown.
            unit.side = unit.side or side
            if self.sport == "basketball":
                unit.over = None
        elif unit.side is None:
            unit.side, unit.over = side, None
        elif unit.over is not None:
            how, reach = unit.over
            if side == unit.side and how == "free throw":
                unit.over = None  # The foul gave them the ball back as well.
            else:
                # Elsewhere a side can have the ball again after its own unit ended: a kick, a throw-in.
                if side == unit.side and self.sport == "basketball":
                    self._doubt(r, f"{side} had the ball again with nothing from the other side")
                self._change(how, reach, side)
        elif side != unit.side:
            how = self.why
            if how is None and r.outcome == "won":
                # A held ball, or a second rebound of one miss.
                how = "missed" if self.miss else "jump ball"
            if how is None and r.continues and self.fouled == unit.side:
                how = "foul"  # The side with the ball fouled, and the other went to the line.
            if how is None:
                how = "lost"
                if self.sport == "basketball":
                    self._doubt(r, f"{side} had the ball with nothing to say how they got it")
            self._change(how, self.now if r.outcome == "won" else before, side)
        unit = self.unit
        if r.control is not None:
            unit.acted = True
            self.why, self.miss = None, False
        elif r.attempt:
            self.miss = False  # A technical foul's shot. What came before it is done with.
        elif r.outcome == "won":
            self.why = None
        self._ends(r, unit)

    def _ends(self, r: Reading, unit: _Open):
        """Whether the unit seems to be over after this action, and how."""
        if r.after == LOOSE:
            # A jump ball for a missed shot leaves it a missed shot.
            self.miss = self.miss or r.outcome == "missed"
            self.why = "missed" if self.miss else "jump ball"
        over = None
        if r.outcome == "won":
            return
        if r.after in SIDES and unit.side not in (None, r.after):
            over = {"lost": "turnover"}.get(r.outcome, r.outcome)
            if self.sport == "basketball" and r.continues:
                over = "free throw"
        elif self.sport not in ("basketball", "american-football") and r.outcome is not None:
            over = r.outcome
        elif self.sport == "american-football" and not r.continues:
            type_ = r.action.detail.get("type")
            if r.action.kind == "score":
                over = "scored" if r.action.side == unit.side else "returned"
            elif r.attempt or type_ == "punt":
                over = "missed" if r.attempt else "punt"
        if over is not None and not (r.continues and self.sport != "basketball"):
            unit.over = (over, self.now)

    def _doubt(self, r: Reading, why: str):
        self.faults.append((r.action.sequence, why))

    def _close_part(self, ended: str | None):
        """End the period or half, and the unit that was going on in it."""
        if self.part is None:
            return
        if self.unit.over is not None and ended is not None:
            how, reach = self.unit.over
            side = OTHER.get(self.unit.side)
            if self.now > reach:
                # The other side had what time was left, and the source lists nothing it did.
                self._change(how, reach, side)
            else:
                self._change(how, self.now, side)
                self.unit = None
        if self.unit is not None:
            self._change(ended or "", self.now, None)
            if ended is None:
                self.done[-1] = replace(self.done[-1], ended=None)
        self.unit = None
        self.parts.append(self.part.close(len(self.parts) + 1, self.now, ended, children=self.done))
        self.part, self.done = None, []

    def result(self, event, state, ended) -> Unit:
        self._close_part("period end" if ended else None)
        whole = _Open("game", None, 0.0)
        whole.home = sum(p.home for p in self.parts)
        whole.away = sum(p.away for p in self.parts)
        whole.actions = sum(p.actions for p in self.parts)
        whole.first = self.parts[0].first if self.parts else None
        whole.last = self.parts[-1].last if self.parts else 0
        return whole.close(1, self.now, "final" if ended else None, children=self.parts)


def units(rules: SportRules, actions: Iterable[Action], *, cutoff: datetime | None = None) -> Units:
    """The hierarchy of one event, from the versions of its actions held at a cutoff.

    An action the rules do not allow is passed over, as ``reduce`` does
    when it is not strict, and counted in the state.
    """
    key = rules.sport.key
    if key not in LEVELS:
        raise ValueError(f"no hierarchy for {key}. Defined: {sorted(LEVELS)}. See define")
    actions = list(actions)
    if not actions:
        raise ValueError("no actions to follow")
    found = list(readings(rules, actions, cutoff=cutoff))
    state = found[-1].state if found else rules.initial()
    if key == "tennis":
        game = _tennis(found)
        faults = ()
    else:
        follow = _Follow(key)
        for reading in found:
            follow.step(reading)
        game = follow.result(actions[0].event, state, rules.terminal(state))
        faults = tuple(follow.faults)
    return Units(actions[0].event, game, state, LEVELS[key], measure(rules), faults)


def _tennis(found: list[Reading]) -> Unit:
    """Sets, games and points. The rules say where each ends, so nothing is inferred here."""
    sets: list[Unit] = []
    games: list[Unit] = []
    points: list[Unit] = []
    count, now = Counter(), 0.0

    def close(level, kids, side, ended, won):
        count[level] += 1
        tally = Counter(k.won for k in kids)
        lowest = level == "game"
        return Unit(
            level, count[level], side, kids[0].start, kids[-1].end, tally["home"], tally["away"],
            kids[0].first, kids[-1].last, sum(k.actions for k in kids),
            len(kids) if lowest else sum(k.attempts for k in kids),
            tally[side] if lowest else sum(k.conversions for k in kids),
            ended, True, tuple(kids), won,
        )  # fmt: skip

    before: State | None = None
    for r in found:
        a, state = r.action, r.state
        if a.kind == "score":
            count["point"] += 1
            points.append(
                Unit(
                    "point", count["point"], r.control, now, now + 1, int(a.side == "home"),
                    int(a.side == "away"), a.sequence, a.sequence, 1, 1, int(bool(r.converted)),
                    "scored", True, (), a.side,
                )
            )  # fmt: skip
            now += 1
            # A game has ended when no points stand in it, and a set when none is being played.
            if state.phase != "live" or not any(state.extras["points"]):
                server = points[0].side
                held = "tiebreak" if before is not None and before.extras["tiebreak"] else None
                how = held or ("held" if a.side == server else "broken")
                games.append(close("game", points, server, how if server else "won", a.side))
                points = []
            if state.phase != "live":
                sets.append(close("set", games, None, "won", a.side))
                games = []
        before = state
    last = found[-1].state if found else None
    if points:
        games.append(close("game", points, points[0].side, None, None))
    if games:
        sets.append(close("set", games, None, None, None))
    if not sets:
        return Unit("game", 1, None, 0.0, 0.0, 0, 0, 0, 0, 0, 0, 0, None, False)
    over = last.phase == "final"
    whole = close("match", sets, None, None, None)
    how = (last.extras["ended"] or "final") if over else None
    return replace(whole, level="game", ended=how)


__all__ = ["LEVELS", "Unit", "Units", "define", "units"]
