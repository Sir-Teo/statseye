"""Partial participation evidence within a single period of a team sport."""

from dataclasses import dataclass
from math import isfinite
from numbers import Real
from typing import Literal


@dataclass(frozen=True, slots=True)
class Presence:
    """Inferred state at the supplied elapsed playing time, in caller units."""

    active: bool | None = None
    started: bool | None = None
    played: float | None = None
    last_seen: float | None = None
    entries: int = 0
    exits: int = 0
    conflicts: int = 0


def _time(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value) or value < 0:
        raise ValueError("expected nonnegative finite elapsed time")
    return float(value)


class Rotation:
    """Process observations in receipt order. Start a fresh instance each period.

    Use only evidence requiring participation. A first exit or touch implies
    participation since the period began. An entry implies prior absence.
    Subsequent contradictory reports supersede the state from that instant.
    Reversed clocks are clamped to the last observation and counted.
    """

    def __init__(self):
        self._players: dict[str, Presence] = {}
        self.elapsed = 0.0
        self.reversals = 0

    def advance(self, elapsed: float) -> None:
        t = _time(elapsed)
        self.reversals += int(t < self.elapsed)
        self.elapsed = max(self.elapsed, t)

    def state(self, player: str) -> Presence:
        if not isinstance(player, str) or not player:
            raise ValueError("expected a participant ID")
        p = self._players.get(player, Presence())
        if p.active:
            return Presence(
                True,
                p.started,
                p.played + (self.elapsed - p.last_seen),
                p.last_seen,
                p.entries,
                p.exits,
                p.conflicts,
            )
        return p

    def observe(self, player: str, evidence: Literal["enter", "exit", "touch"]) -> None:
        """Record an observation at the current clock, after advance()."""
        if evidence not in ("enter", "exit", "touch"):
            raise ValueError("invalid participation evidence")
        p = self.state(player)
        before = evidence != "enter"
        after = evidence != "exit"
        initial = after if self.elapsed == 0 else before
        self._players[player] = Presence(
            after,
            initial if p.started is None else p.started,
            self.elapsed * before if p.played is None else p.played,
            self.elapsed,
            p.entries + int(evidence == "enter"),
            p.exits + int(evidence == "exit"),
            p.conflicts + int(p.active is not None and before != p.active),
        )
