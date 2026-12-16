"""Seasons: a competition frozen at a cutoff, and every way it could go from there.

See docs/seasons.md.
"""

from .bracket import Bracket, Bye, Entrant, Loser, Seed, Tie, Winner, knockout
from .change import Explanation, Lever, SeasonComparison, explain_change
from .competition import REGULAR, Competition, Team
from .feeds import Feed, Seasons, read_result
from .night import Night
from .outlook import Chance, SeasonFuture, TeamOutlook
from .path import Path
from .proof import Claim
from .providers import Goals, Law, Margins, Matchup, Matrix, Provider, Strengths
from .questions import Brief, Exits, Rooting, Route, brief
from .ranking import Ranking, Standings, Step, Table, rank, rank_many
from .refresh import Reuse, refresh
from .snapshot import Fixture, Listing, Result, Row, Season, SeasonAudit, freeze
from .timeline import Limits, Projection, Projector, Records, Source, Store, replay

__all__ = [
    "Bracket",
    "Brief",
    "Bye",
    "Chance",
    "Claim",
    "Competition",
    "Entrant",
    "Exits",
    "Explanation",
    "Feed",
    "Fixture",
    "Goals",
    "Law",
    "Lever",
    "Limits",
    "Listing",
    "Loser",
    "Margins",
    "Matchup",
    "Matrix",
    "Night",
    "Path",
    "Projection",
    "Projector",
    "Provider",
    "REGULAR",
    "Ranking",
    "Records",
    "Result",
    "Reuse",
    "Rooting",
    "Route",
    "Row",
    "Season",
    "SeasonAudit",
    "SeasonComparison",
    "SeasonFuture",
    "Seasons",
    "Seed",
    "Source",
    "Standings",
    "Step",
    "Store",
    "Strengths",
    "Table",
    "Team",
    "TeamOutlook",
    "Tie",
    "Winner",
    "brief",
    "explain_change",
    "freeze",
    "knockout",
    "rank",
    "rank_many",
    "read_result",
    "refresh",
    "replay",
]
