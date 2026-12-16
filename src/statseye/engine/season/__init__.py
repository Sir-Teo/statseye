"""Seasons: a competition frozen at a cutoff, and every way it could go from there.

See docs/seasons.md.
"""

from .bracket import Bracket, Bye, Entrant, Loser, Seed, Tie, Winner, knockout
from .competition import REGULAR, Competition, Team
from .feeds import Feed, Seasons, read_result
from .ranking import Ranking, Standings, Step, Table, rank, rank_many
from .snapshot import Fixture, Listing, Result, Row, Season, SeasonAudit, freeze

__all__ = [
    "REGULAR",
    "Bracket",
    "Bye",
    "Competition",
    "Entrant",
    "Feed",
    "Fixture",
    "Listing",
    "Loser",
    "Ranking",
    "Result",
    "Row",
    "Season",
    "SeasonAudit",
    "Seasons",
    "Seed",
    "Standings",
    "Step",
    "Table",
    "Team",
    "Tie",
    "Winner",
    "freeze",
    "knockout",
    "rank",
    "rank_many",
    "read_result",
]
