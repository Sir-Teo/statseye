"""StatsEye Engine: one interface for forecasts in any sport (needs the ``fit`` extra).

Give it an event, a moment and a question. Existing models answer through
adapters, unchanged. See docs/unified.md.
"""

from .adapters import AWAY, HOME, FinishLive, NBAPregame, OnlineOutcome, Scenario, simulated
from .api import Engine, Game
from .future import (
    Ambiguous,
    Block,
    Branch,
    Change,
    Comparison,
    Distribution,
    EventKey,
    Future,
    Provenance,
    Unlinked,
    Unsupported,
)
from .query import RESULT, Event, Quantity, away, draw, home, margin, player, result, total
from .scoring import Scorecard
from .sports import BASKETBALL, SOCCER, Checkpoint, GameState, Known, Sport

__all__ = [
    "AWAY",
    "Ambiguous",
    "BASKETBALL",
    "HOME",
    "RESULT",
    "SOCCER",
    "Block",
    "Branch",
    "Change",
    "Checkpoint",
    "Comparison",
    "Distribution",
    "Engine",
    "Event",
    "EventKey",
    "FinishLive",
    "Future",
    "Game",
    "GameState",
    "Known",
    "NBAPregame",
    "OnlineOutcome",
    "Provenance",
    "Quantity",
    "Scenario",
    "Scorecard",
    "Sport",
    "Unlinked",
    "Unsupported",
    "away",
    "draw",
    "home",
    "margin",
    "player",
    "result",
    "simulated",
    "total",
]
