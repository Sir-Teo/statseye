"""StatsEye Engine: one interface for forecasts in any sport (needs the ``fit`` extra).

Give it an event, a moment and a question. Existing models answer through
adapters, unchanged. See docs/unified.md.
"""

from .adapters import AWAY, HOME, FinishLive, NBAPregame, OnlineOutcome, Scenario, simulated
from .api import Engine, Game
from .audit import Audit
from .future import (
    Ambiguous,
    Block,
    Branch,
    Change,
    ChangeEstimate,
    Comparison,
    Distribution,
    EventKey,
    Future,
    MeanEstimate,
    ProbabilityEstimate,
    Provenance,
    Unlinked,
    Unsupported,
)
from .protocols import INTERFACE
from .query import (
    RESULT,
    Event,
    Quantity,
    away,
    draw,
    home,
    margin,
    overtimes,
    player,
    result,
    total,
)
from .scoring import Scorecard
from .simulation import NBAPaths, PathsGame
from .sports import (
    BASKETBALL,
    FOOTBALL,
    SOCCER,
    TENNIS,
    Checkpoint,
    GameState,
    Known,
    Sport,
)

__all__ = [
    "AWAY",
    "Ambiguous",
    "Audit",
    "BASKETBALL",
    "FOOTBALL",
    "HOME",
    "INTERFACE",
    "RESULT",
    "SOCCER",
    "TENNIS",
    "Block",
    "Branch",
    "Change",
    "ChangeEstimate",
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
    "MeanEstimate",
    "NBAPaths",
    "NBAPregame",
    "OnlineOutcome",
    "PathsGame",
    "ProbabilityEstimate",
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
    "overtimes",
    "player",
    "result",
    "simulated",
    "total",
]
