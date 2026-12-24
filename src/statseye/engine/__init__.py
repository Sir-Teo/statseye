"""StatsEye Engine: one interface for forecasts in any sport (needs the ``fit`` extra).

Give it an event, a moment and a question. Existing models answer through
adapters, unchanged. See docs/unified.md.
"""

from .adapters import AWAY, HOME, FinishLive, NBAPregame, OnlineOutcome, Scenario, simulated
from .analytics import History, Summary
from .api import Engine, Game
from .audit import Audit, Coverage
from .contests import Contests, Listed
from .fields import Fields, Listing, entrant, field_sport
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
from .identity import Identity, Merged, Ref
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
from .relative import Perspective
from .scoring import Scorecard
from .simulation import NBAPaths, PathsGame
from .sports import (
    BASKETBALL,
    FOOTBALL,
    SOCCER,
    TENNIS,
    TENNIS_FIVE,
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
    "TENNIS_FIVE",
    "Block",
    "Branch",
    "Change",
    "ChangeEstimate",
    "Checkpoint",
    "Coverage",
    "Comparison",
    "Contests",
    "Distribution",
    "Engine",
    "Event",
    "EventKey",
    "Fields",
    "FinishLive",
    "Future",
    "History",
    "Identity",
    "Game",
    "GameState",
    "Known",
    "Listed",
    "Listing",
    "MeanEstimate",
    "Merged",
    "NBAPaths",
    "NBAPregame",
    "OnlineOutcome",
    "PathsGame",
    "Perspective",
    "ProbabilityEstimate",
    "Provenance",
    "Quantity",
    "Ref",
    "Scenario",
    "Scorecard",
    "Sport",
    "Summary",
    "Unlinked",
    "Unsupported",
    "away",
    "draw",
    "entrant",
    "field_sport",
    "home",
    "margin",
    "overtimes",
    "player",
    "result",
    "simulated",
    "total",
]
