"""Real leagues for the page in the browser, so that nobody has to bring a file.

    python -m tools.leagues --into FOLDER

It writes one CSV for each league below, with this season and the two before it, in the form that
StatsEye reads. They are as new as the moment they were fetched. Only sources whose licence lets
anybody pass the scores on are here. The NHL's is not among them, and the NBA season of 2026-27 is
reserved by ``research/decisions.md``.
"""

import argparse
import csv
import io
import json
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from research.freeze.matchday import GERMANY, NFL, _get, german_games, season_of
from statseye.gui.read import read
from statseye.gui.within import learned

FIELDS = "date", "season", "home", "away", "home_score", "away_score", "neutral"
LEARNED = "who", "rest", "cup"
"""The work that every visitor would otherwise wait for: the strengths, the rest of the season and a cup."""
SEASONS = 3
"""More of them take longer in a browser and hardly change what is forecast."""
GERMAN = {"source": "OpenLigaDB", "license": "ODbL 1.0", "points": "3-1-0"}
LEAGUES = {
    "bl1": {"title": "Bundesliga", **GERMAN},
    "bl2": {"title": "2. Bundesliga", **GERMAN},
    "nfl": {"title": "NFL", "source": "nflverse", "license": "CC BY 4.0", "points": "2-1-0"},
}
TEAMS = dict(
    part.split(" ", 1)
    for part in (
        "ARI Arizona Cardinals|ATL Atlanta Falcons|BAL Baltimore Ravens|BUF Buffalo Bills|"
        "CAR Carolina Panthers|CHI Chicago Bears|CIN Cincinnati Bengals|CLE Cleveland Browns|"
        "DAL Dallas Cowboys|DEN Denver Broncos|DET Detroit Lions|GB Green Bay Packers|"
        "HOU Houston Texans|IND Indianapolis Colts|JAX Jacksonville Jaguars|KC Kansas City Chiefs|"
        "LA Los Angeles Rams|LAC Los Angeles Chargers|LV Las Vegas Raiders|MIA Miami Dolphins|"
        "MIN Minnesota Vikings|NE New England Patriots|NO New Orleans Saints|NYG New York Giants|"
        "NYJ New York Jets|PHI Philadelphia Eagles|PIT Pittsburgh Steelers|SEA Seattle Seahawks|"
        "SF San Francisco 49ers|TB Tampa Bay Buccaneers|TEN Tennessee Titans|WAS Washington Commanders"
    ).split("|")
)


def nfl_games(text: str, since: int) -> list[tuple]:
    """One row for each game from the season ``since`` on, with the teams' full names."""
    return sorted(
        (r["gameday"], int(r["season"]), TEAMS[r["home_team"]], TEAMS[r["away_team"]],
         r["home_score"], r["away_score"], int(r["location"] == "Neutral"))
        for r in csv.DictReader(io.StringIO(text)) if int(r["season"]) >= since
    )  # fmt: skip


def written(rows: Iterable[tuple]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)
    return out.getvalue()


def fetch(today: date) -> dict[str, str]:
    """The CSV of each league."""
    years = range(season_of(today) - SEASONS + 1, season_of(today) + 1)
    out = {
        league: written(
            sorted(r for y in years for r in german_games(json.loads(_get(f"{GERMANY}{league}/{y}")), y))
        )
        for league in ("bl1", "bl2")
    }
    return out | {"nfl": written(nfl_games(_get(NFL).decode("utf-8-sig"), years[0]))}


def told(files: dict[str, str]) -> list[dict]:
    """What the page shows of each league before it is opened."""
    out = []
    for league, text in files.items():
        rows = list(csv.DictReader(io.StringIO(text)))
        over = [r["date"] for r in rows if r["home_score"] != ""]
        ahead = len(over) < len(rows)
        out.append({"id": league, **LEAGUES[league], "through": max(over),
                    "learned": [w for w in LEARNED if ahead or w != "rest"]})  # fmt: skip
    return out


def known(files: dict[str, str]) -> dict[str, bytes]:
    """What was learned of each league, so that its forecasts are there at once."""
    return {
        f"{league['id']}-{what}.bin": learned(what, read(files[league["id"]].encode(), league["title"]))
        for league in told(files)
        for what in league["learned"]
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--into", type=Path, required=True, metavar="FOLDER")
    folder = parser.parse_args(argv).into
    folder.mkdir(parents=True, exist_ok=True)
    files = fetch(datetime.now(UTC).date())
    for league, text in files.items():
        (folder / f"{league}.csv").write_text(text, encoding="utf-8", newline="")
    for league in told(files):
        print(f"{league['title']}, results through {league['through']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
