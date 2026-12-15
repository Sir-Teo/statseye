"""Who was on the floor: lineups followed from a game's substitutions.

Given each side's starters, the substitutions among a game's actions say
who was playing at every moment. From that come each player's time on
the floor, the score while they were on it, and the same for any group
of players together.

    told = lineups(BASKETBALL_RULES, actions, {"home": [...], "away": [...]})
    told.seconds()["3202"], told.plus_minus()["3202"]
    told.on("home", 1440.0)            # the five on the floor at halftime
    told.together("3202", "4433192")   # time and score with both on the floor
    told.split("3202")                 # their side's score with them on and off

Nothing is guessed. A substitution that names a player who is not on
the floor, or brings on one who already is, is applied as written and
listed under ``faults``, as is a score, a shot or a turnover by a
player the lineup does not hold. A game with faults has lineups that
disagree with its own play list somewhere, and says so. A play list
can also be wrong and agree with itself: a change nobody recorded,
followed by nothing that gives it away. That cannot be seen from here.

A player sent off, in a sport where that leaves a side short, goes off
with nobody coming on: an action whose detail says ``sent_off`` takes
its first actor off the floor from then.

A free throw is counted for the players on the floor when the foul was
called, since substitutions are made between the foul and the shots. A
technical free throw is counted for those on the floor when it is
shot. These are the conventions that best match published box scores.
They are stated here because other conventions exist, and a few
unusual sequences are scored differently by the leagues' own scorers.

Time is game time played, overtime included, in seconds. These are
descriptions of games already played. Nothing here is a forecast or a
rating of any player.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from .future import EventKey
from .grammar import SIDES, Action, SportRules, current

OTHER = {"home": "away", "away": "home"}
ACTS = {"score": "scored", "attempt": "shot", "turnover": "lost the ball"}
"""What only a player on the floor does, and how a fault names it."""


@dataclass(frozen=True, slots=True)
class Stint:
    """One side's players on the floor together, from one change to the next."""

    side: str
    players: tuple[str, ...]
    start: float
    end: float
    scored: int
    conceded: int

    @property
    def seconds(self) -> float:
        return self.end - self.start

    @property
    def margin(self) -> int:
        return self.scored - self.conceded


@dataclass(frozen=True, slots=True)
class Fault:
    """A place where the play list and the lineup it implies disagree."""

    at: float
    """Game seconds played when it happened."""
    sequence: int
    side: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class Tally:
    """Time on the floor and the score during it, from one side's point of view."""

    seconds: float
    scored: int
    conceded: int

    @property
    def margin(self) -> int:
        return self.scored - self.conceded


class _Open:
    __slots__ = ("conceded", "end", "players", "scored", "side", "start")

    def __init__(self, side, players, start):
        self.side, self.players, self.start = side, frozenset(players), start
        self.end = None
        self.scored = self.conceded = 0


def _add(stints: Iterable[Stint]) -> Tally:
    stints = list(stints)
    return Tally(
        sum(s.seconds for s in stints),
        sum(s.scored for s in stints),
        sum(s.conceded for s in stints),
    )


@dataclass(frozen=True)
class Lineups:
    """One game's lineups: each side's stints in order, and what could not be followed."""

    event: EventKey
    size: int
    """Players a side has on the floor."""
    stints: tuple[Stint, ...]
    faults: tuple[Fault, ...]
    played: float
    """Game seconds played by the last action, overtime included."""
    finished: bool
    skipped: int
    """Actions the rules did not allow, passed over."""

    @property
    def sound(self) -> bool:
        """Whether the play list and the lineups agree throughout."""
        return not self.faults

    def of(self, side: str) -> tuple[Stint, ...]:
        """One side's stints in order."""
        if side not in SIDES:
            raise ValueError("a side is home or away")
        return tuple(s for s in self.stints if s.side == side)

    def players(self, side: str | None = None) -> tuple[str, ...]:
        """Everyone who was on the floor, for one side or both."""
        chosen = self.stints if side is None else self.of(side)
        return tuple(sorted({p for s in chosen for p in s.players}))

    def side(self, player: str) -> str:
        """The side a player was on the floor for."""
        sides = {s.side for s in self.stints if str(player) in s.players}
        if len(sides) != 1:
            raise ValueError(
                f"{player} was on the floor for {'both sides' if sides else 'neither side'}"
            )
        return sides.pop()

    def on(self, side: str, played: float) -> tuple[str, ...] | None:
        """Who was on the floor for a side once that much game time had been played.

        At the instant of a change, those who came on. None once the
        game had gone no further.
        """
        found = None
        for stint in self.of(side):
            if stint.start <= played and (played < stint.end or stint.end == self.played):
                found = stint.players
        return found if played <= self.played else None

    def seconds(self) -> dict[str, float]:
        """Each player's game time on the floor."""
        found: dict[str, float] = {}
        for stint in self.stints:
            for player in stint.players:
                found[player] = found.get(player, 0.0) + stint.seconds
        return dict(sorted(found.items()))

    def plus_minus(self) -> dict[str, int]:
        """For each player, their side's points less the other side's while they were on the floor."""
        found: dict[str, int] = {}
        for stint in self.stints:
            for player in stint.players:
                found[player] = found.get(player, 0) + stint.margin
        return dict(sorted(found.items()))

    def together(self, *players: str) -> Tally:
        """Time and score with all the named players of one side on the floor."""
        if not players:
            raise ValueError("name at least one player")
        wanted = {str(p) for p in players}
        side = {self.side(p) for p in wanted}
        if len(side) != 1:
            raise ValueError("players on the floor together are of one side")
        return _add(s for s in self.of(side.pop()) if wanted <= set(s.players))

    def split(self, player: str) -> dict[str, Tally]:
        """A player's side with them ``on`` the floor and with them ``off`` it."""
        mine = self.of(self.side(player))
        return {
            "on": _add(s for s in mine if str(player) in s.players),
            "off": _add(s for s in mine if str(player) not in s.players),
        }

    def to_dict(self) -> dict:
        return {
            "event": list(self.event),
            "size": self.size,
            "played": self.played,
            "finished": self.finished,
            "skipped": self.skipped,
            "stints": [
                {
                    "side": s.side,
                    "players": list(s.players),
                    "start": s.start,
                    "end": s.end,
                    "scored": s.scored,
                    "conceded": s.conceded,
                }
                for s in self.stints
            ],
            "faults": [
                {"at": f.at, "sequence": f.sequence, "side": f.side, "reason": f.reason}
                for f in self.faults
            ],
        }


def _played(rules, state) -> float:
    """Game seconds played at a state, overtime included."""
    done = state.period - 1 if state.phase == "live" else state.period
    played = float(sum(rules.length(period) for period in range(1, max(done, 0) + 1)))
    if state.phase == "live" and state.clock is not None:
        played += rules.length(state.period) - state.clock
    return played


def lineups(
    rules: SportRules,
    actions: Iterable[Action],
    starters: Mapping[str, Iterable[str]],
    *,
    cutoff: datetime | None = None,
) -> Lineups:
    """Follow one game's lineups from its starters and its substitutions.

    ``starters`` gives each side's players on the floor at the start, in
    the same identifiers the actions use for their actors. A
    substitution names who comes on and then who goes off. Pass any
    versions of the game's actions: corrections received by ``cutoff``
    are applied, and an action the rules do not allow is passed over
    and counted.
    """
    if not hasattr(rules, "length"):
        raise ValueError("lineups are followed in a sport of timed periods")
    actions = list(actions)
    if not actions:
        raise ValueError("no actions to follow")
    if set(starters) != set(SIDES):
        raise ValueError("give the starters of the home side and of the away side")
    on = {side: [str(p) for p in starters[side]] for side in SIDES}
    size = len(on["home"])
    if not size or len(on["away"]) != size:
        raise ValueError("the two sides start with the same number of players, at least one")
    if any(len(set(on[side])) != size for side in SIDES) or set(on["home"]) & set(on["away"]):
        raise ValueError("a player starts once, for one side")
    now = 0.0
    floor = {side: _Open(side, on[side], now) for side in SIDES}
    # The players on the floor when the last foul was called: its free throws are theirs.
    fouled = dict(floor)
    done: list[_Open] = []
    faults: list[Fault] = []
    state, skipped = rules.initial(), 0
    for action in current(actions, cutoff):
        if rules.legal(state, action) is not None:
            skipped += 1
            continue
        state = rules.apply(state, action)
        now = max(now, _played(rules, state))
        side = action.side

        def fault(reason, at=now, action=action, side=side):
            faults.append(Fault(at, action.sequence, side, reason))

        if action.kind == "foul":
            fouled = dict(floor)
        elif action.kind == "score":
            free = action.detail.get("free_throw") and not action.detail.get("technical")
            credited = fouled if free else floor
            credited[side].scored += action.points
            credited[OTHER[side]].conceded += action.points
        if action.kind in ACTS and side is not None and action.actors:
            # Whoever shoots or loses the ball is on the floor, or was when the foul
            # that brought the play about was called. An own goal is scored by a
            # player of the side it counts against.
            who = action.actors[0]
            own = OTHER[side] if action.detail.get("own_goal") else side
            if who not in floor[own].players and who not in fouled[own].players:
                fault(f"{who} {ACTS[action.kind]} and was not on the floor")
        if action.detail.get("sent_off") and side is not None and action.actors:
            # A player sent off leaves and nobody comes on. One sent off from the bench,
            # or after being taken off, changes nothing on the floor.
            held = floor[side].players
            if action.actors[0] in held:
                floor[side].end = now
                done.append(floor[side])
                floor[side] = _Open(side, held - {action.actors[0]}, now)
        if action.kind == "substitution":
            if side is None or len(action.actors) != 2:
                fault("a substitution without its side or without both players")
                continue
            enters, leaves = action.actors
            held = floor[side].players
            if leaves not in held:
                fault(f"{leaves} went off and was not on the floor")
            if enters in held or enters in floor[OTHER[side]].players:
                fault(f"{enters} came on and was already on the floor")
            changed = (held - {leaves}) | {enters}
            if changed != held:
                floor[side].end = now
                done.append(floor[side])
                floor[side] = _Open(side, changed, now)
    # A change made and undone at one instant leaves a stint of no time and no score.
    kept = [s for s in done if s.end > s.start or s.scored or s.conceded]
    # Those on the floor at the last action are kept, however briefly they had been on.
    for stint in floor.values():
        stint.end = now
        kept.append(stint)
    kept.sort(key=lambda s: (s.start, s.end, s.side))
    return Lineups(
        event=actions[0].event,
        size=size,
        stints=tuple(
            Stint(s.side, tuple(sorted(s.players)), s.start, s.end, s.scored, s.conceded)
            for s in kept
        ),
        faults=tuple(faults),
        played=now,
        finished=rules.terminal(state),
        skipped=skipped,
    )


__all__ = ["Fault", "Lineups", "Stint", "Tally", "lineups"]
