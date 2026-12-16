"""The Premier League as a declared competition: twenty clubs, a table by points, no bracket.

Clubs level on points are separated by goal difference and then goals
scored. Once every game has been played, clubs still level are separated
by points in the games between them, then by goals scored away in those
games. What is left is settled by a play-off, which is never played here.

Those are rules C.4 to C.7 and C.17 of the 2024/25 handbook, as the
league quotes them at premierleague.com/en/news/4183163, read on
2026-12-16. Other seasons' handbooks were not read.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core import instant
from .competition import Competition, Team
from .ranking import Ranking
from .snapshot import Listing, Result, freeze

RANKING = Ranking(
    order="points",
    two=("margin", "scored"),
    many=("margin", "scored"),
    last=("each_other", "each_other_away"),
    lots="a play-off on neutral ground, where the title, relegation or another competition hangs on it",
)
RELEASE = timedelta(hours=3)
"""How long after a match began the archive's result of it counts as known."""


def premier_league(season: int | str, teams, *, places=None) -> Competition:
    """One Premier League season, named for the year it ends in.

    ``places`` adds what other places are worth that season, such as
    ``{"top-four": (1, 2, 3, 4)}``. Places in European competitions also
    depend on cups and on other leagues, so none is declared here.
    """
    teams = tuple(t if isinstance(t, Team) else Team(t) for t in teams)
    if len(teams) != 20:
        raise ValueError(f"the league has twenty clubs, not {len(teams)}")
    return Competition(
        sport="soccer",
        key="premier-league",
        season=str(int(season)),
        version="premier-league-2025.1",
        teams=teams,
        games=38,
        draws=True,
        points=(3, 1, 0),
        ranking=RANKING,
        places={**(places or {}), "champion": (1,), "relegated": (18, 19, 20)},
        zone="Europe/London",
        sources=(
            "https://www.premierleague.com/en/news/4183163 (rules C.4 to C.7 and C.17, "
            "read 2026-12-16)",
            "https://www.premierleague.com/en/premier-league-explained (format, read 2026-12-16)",
        ),
        notes=(
            "the tie-break text is the 2024/25 handbook's. Other seasons' were not read",
            "the league uses games between level clubs only where the title, relegation or "
            "another competition hangs on it. Here they order every place",
            "points deducted from a club are not taken into account",
        ),
    )


def archive(folder, *, as_of=None):
    """The 2017-18 season from the public soccer match archive, as of a time.

    The file was put together after the season, with each match at the
    date it was played. So each fixture's basis is ``archive``. A result
    counts three hours after its match began, and until then the match is
    under way.
    """
    folder = Path(folder)
    for name in ("matches_England.json", "teams.json"):
        if not (folder / name).is_file():
            raise FileNotFoundError(f"{folder} holds no {name}")
    matches = json.loads((folder / "matches_England.json").read_text(encoding="utf-8"))
    known = json.loads((folder / "teams.json").read_text(encoding="utf-8"))
    names = {team["wyId"]: team["name"] for team in known}
    when = lambda m: datetime.fromisoformat(m["dateutc"]).replace(tzinfo=UTC)  # noqa: E731
    cutoff = max(map(when, matches)) + RELEASE if as_of is None else instant(as_of)
    listings, clubs = [], set()
    for match in sorted(matches, key=lambda m: m["wyId"]):
        sides = {side["side"]: side for side in match["teamsData"].values()}
        home, away = sides["home"], sides["away"]
        clubs |= {home["teamId"], away["teamId"]}
        starts, result, said = when(match), None, "scheduled"
        if starts + RELEASE <= cutoff:
            result, said = Result.score(home["score"], away["score"]), "final"
        elif starts <= cutoff:
            said = "started"
        listings.append(
            Listing(
                source="wyscout-archive",
                id=str(match["wyId"]),
                home=str(home["teamId"]),
                away=str(away["teamId"]),
                starts=starts,
                status=said,
                result=result,
                basis="archive",
            )
        )
    teams = [Team(str(id), names[id]) for id in sorted(clubs)]
    return freeze(
        premier_league(2018, teams),
        listings,
        cutoff,
        origin={
            "archive": "matches_England",
            "release_hours": RELEASE / timedelta(hours=1),
        },
    )


__all__ = ["RANKING", "archive", "premier_league"]
