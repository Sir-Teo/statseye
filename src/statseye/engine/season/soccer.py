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
from dataclasses import dataclass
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


@dataclass(frozen=True)
class League:
    """One of the other leagues of the public match archive, as it is declared here."""

    key: str
    name: str
    file: str
    clubs: int
    zone: str
    ranking: Ranking
    relegated: tuple[int, ...]
    notes: tuple[str, ...]


UNREAD = ("the order of the table is written down as it is generally told of the 2017/18 season. "
          "The league's own rules were not read, so no text of them is cited")  # fmt: skip
UNCOUNTED = "points deducted from a club are not taken into account"
BY_GOALS = Ranking(
    order="points", two=("margin", "scored"), many=("margin", "scored"),
    last=("each_other", "each_other_away"),
    lots="whatever the league does with clubs still level, which is not done here",
)  # fmt: skip
"""Goal difference, then goals scored, and the games between level clubs only at the end."""
BY_EACH_OTHER = Ranking(
    order="points", two=("each_other", "margin", "scored"), many=("each_other", "margin", "scored"),
    lots="whatever the league does with clubs still level, which is not done here",
)  # fmt: skip
"""The games between level clubs first, then goal difference and goals scored."""
EACH_OTHER = (
    "clubs level on points are ordered by the points of the games between them, then by goal "
    "difference in all games. The league puts goal difference in the games between them in "
    "between, which is not counted here",
    "the league uses the games between level clubs only once they have met twice. Here a table "
    "of an earlier day uses them as far as they were played. A season that is played out has "
    "all of them",
)

LEAGUES = {
    "spain": League("la-liga", "La Liga", "matches_Spain.json", 20, "Europe/Madrid",
                    BY_EACH_OTHER, (18, 19, 20), (UNREAD, *EACH_OTHER, UNCOUNTED)),
    "germany": League("bundesliga", "Bundesliga", "matches_Germany.json", 18, "Europe/Berlin",
                      BY_GOALS, (17, 18),
                      (UNREAD, "the club in 16th place plays one of the second division for its "
                       "place. That is not played here, and it does not count as relegated",
                       UNCOUNTED)),
    "italy": League("serie-a", "Serie A", "matches_Italy.json", 20, "Europe/Rome",
                    BY_EACH_OTHER, (18, 19, 20), (UNREAD, *EACH_OTHER, UNCOUNTED)),
    "france": League("ligue-1", "Ligue 1", "matches_France.json", 20, "Europe/Paris",
                     BY_GOALS, (19, 20),
                     (UNREAD, "the club in 18th place plays one of the second division for its "
                      "place. That is not played here, and it does not count as relegated",
                      UNCOUNTED)),
}  # fmt: skip
"""The leagues of the archive beside the Premier League, by the country its files are named for."""
COUNTRIES = ("england", *LEAGUES)


def league(country: str, season: int | str, teams, *, places=None) -> Competition:
    """One season of a league of the archive, named for the year it ends in."""
    if country == "england":
        return premier_league(season, teams, places=places)
    if country not in LEAGUES:
        raise ValueError(f"no league of {country!r} is declared. Known: {', '.join(COUNTRIES)}")
    held = LEAGUES[country]
    teams = tuple(t if isinstance(t, Team) else Team(t) for t in teams)
    if len(teams) != held.clubs:
        raise ValueError(f"{held.name} has {held.clubs} clubs, not {len(teams)}")
    return Competition(
        sport="soccer",
        key=held.key,
        season=str(int(season)),
        version=f"{held.key}-2018.1",
        teams=teams,
        games=2 * (held.clubs - 1),
        draws=True,
        points=(3, 1, 0),
        ranking=held.ranking,
        places={**(places or {}), "champion": (1,), "relegated": held.relegated},
        zone=held.zone,
        sources=(),
        notes=held.notes,
    )


def archive(folder, *, as_of=None, country: str = "england"):
    """The 2017-18 season of one league from the public soccer match archive, as of a time.

    The file was put together after the season, with each match at the
    date it was played. So each fixture's basis is ``archive``. A result
    counts three hours after its match began, and until then the match is
    under way.
    """
    folder = Path(folder)
    if country != "england" and country not in LEAGUES:
        raise ValueError(f"no league of {country!r} is declared. Known: {', '.join(COUNTRIES)}")
    file = "matches_England.json" if country == "england" else LEAGUES[country].file
    for name in (file, "teams.json"):
        if not (folder / name).is_file():
            raise FileNotFoundError(f"{folder} holds no {name}")
    matches = json.loads((folder / file).read_text(encoding="utf-8"))
    known = json.loads((folder / "teams.json").read_text(encoding="utf-8"))
    names = {team["wyId"]: _plain(team["name"]) for team in known}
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
        league(country, 2018, teams),
        listings,
        cutoff,
        origin={
            "archive": file.removesuffix(".json"),
            "release_hours": RELEASE / timedelta(hours=1),
        },
    )


def _plain(name: str) -> str:
    """A club's name as it is written. The archive's file has letters beyond ASCII as escapes
    of their own, which reading it as JSON leaves in the text."""
    if "\\u" not in name:
        return name
    try:
        return name.encode("ascii").decode("unicode_escape")
    except UnicodeError:
        return name


__all__ = ["COUNTRIES", "LEAGUES", "RANKING", "League", "archive", "league", "premier_league"]
