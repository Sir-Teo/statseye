"""Local, pinned inputs to the scores-only league comparison. No downloads."""

import csv
from collections import Counter
from datetime import date, datetime
from itertools import groupby
from pathlib import Path

from research.owned import data
from statseye.engine.season.nba import TEAMS
from statseye.nba import STANDARD_GAMES, archive_files


def recent(folder: Path, year: int) -> list[dict]:
    """Check team logs against the schedule before extracting regular-season scores."""
    if year not in range(2022, 2027):
        raise ValueError("Expected an NBA season ending in 2022 through 2026")
    files = archive_files(folder, year)
    schedule = str(folder / files["schedule"]["name"])
    logs = str(folder / files["team_game_logs"]["name"])
    return _nba_scores(schedule, logs, year, STANDARD_GAMES)


def _nba_scores(schedule: str, logs: str, year: int, expected: int) -> list[dict]:
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        n = db.execute(
            "SELECT count(*) FROM read_parquet(?) WHERE game_id LIKE '002%'", [logs]
        ).fetchone()[0]
        matches = db.execute(
            """
            SELECT s.game_id, s.game_date, s.home_team_id, s.away_team_id, h.pts, a.pts, s.neutral_site
            FROM read_parquet(?) s
            JOIN read_parquet(?) h ON h.game_id = s.game_id AND h.team_id = s.home_team_id
            JOIN read_parquet(?) a ON a.game_id = s.game_id AND a.team_id = s.away_team_id
            WHERE s.game_id LIKE '002%' AND s.status = 'final' AND s.game_type = 'regular_season'
              AND s.season = ? AND h.season = s.season AND a.season = s.season
              AND s.game_date = h.game_date AND s.game_date = a.game_date
              AND h.opp_team_id = a.team_id AND a.opp_team_id = h.team_id
              AND ((s.neutral_site AND h.home IS NULL AND a.home IS NULL)
                OR (NOT s.neutral_site AND h.home AND NOT a.home))
              AND h.pts > 0 AND a.pts > 0 AND h.pts != a.pts
              AND h.win = (h.pts > a.pts) AND a.win = (a.pts > h.pts)
              AND h.plus_minus = h.pts - a.pts AND a.plus_minus = -h.plus_minus
            ORDER BY s.game_date, s.game_id
        """,
            [schedule, logs, logs, year],
        ).fetchall()
    if n != 2 * expected or len(matches) != expected or len({m[0] for m in matches}) != expected:
        raise ValueError(f"Missing, inconsistent or duplicated games in {year}")
    rows = [
        dict(
            date=day.isoformat(),
            season=str(year),
            home=TEAMS[h][0],
            away=TEAMS[a][0],
            home_score=str(hp),
            away_score=str(ap),
            neutral="1" if neutral else "",
        )
        for _, day, h, a, hp, ap, neutral in matches
    ]
    counts = Counter(r[side] for r in rows for side in ("home", "away"))
    if len(counts) != 30 or (expected == STANDARD_GAMES and set(counts.values()) != {82}):
        raise ValueError(f"Unexpected teams or appearance counts in {year}")
    if len({(r["date"], r[side]) for r in rows for side in ("home", "away")}) != n:
        raise ValueError(f"Duplicate team on same date in {year}")
    return rows


def _football(schedule: Path, year: int) -> list[dict]:
    # The earlier study used nfl.csv from an independent project snapshot.
    trials = Path(__file__).resolve().parents[1] / "trials.sha256"
    pin = next(
        line.split()[0] for line in trials.read_text().splitlines() if line.endswith(" nfl.csv")
    )
    if data._sha(schedule) != pin:
        raise ValueError("NFL schedule differs from research/trials.sha256")
    with schedule.open(encoding="utf-8-sig") as stream:
        return [
            data._row(
                date.fromisoformat(r["gameday"]),
                year,
                data.MOVED.get(r["home_team"], r["home_team"]),
                data.MOVED.get(r["away_team"], r["away_team"]),
                r["home_score"],
                r["away_score"],
                r["location"] == "Neutral",
            )
            for r in csv.DictReader(stream)
            if r["season"] == str(year)
            and r["game_type"] == "REG"
            and r["home_score"] not in ("", "NA")
        ]


def season(league: str, year: int, nba: Path, nfl: Path | None) -> list[dict]:
    if league == "nba_recent":
        return recent(nba, year)
    if league == "nfl" and nfl is not None:
        return _football(nfl, year)
    if changed := data.changed(data.LEAGUES[league].files(year)):
        raise ValueError(f"Missing or changed files: {changed}")
    if league == "mlb":
        # Unlike the standings study, withhold doubleheaders together on the
        # actual date. Use the completion date for suspended games.
        names = {"ATH": "OAK", "FLO": "MIA", "MON": "WAS"}
        return [
            data._row(
                datetime.strptime(r[13].split(",")[0] or r[0], "%Y%m%d").date(),
                year,
                names.get(r[6], r[6]),
                names.get(r[3], r[3]),
                r[10],
                r[9],
            )
            for r in data._mlb_all(year)
        ]
    return list(data.games(league, year))


def blocks(seasons, width):
    for _, consecutive in groupby(enumerate(seasons), lambda pair: pair[1] - pair[0]):
        years = [y for i, y in consecutive]
        span = width or len(years)
        for i in range(0, len(years), span):
            yield years[i : i + span]


def histories(mode):
    width = {"continuous": 0, "pairs": 2, "opening": 1}[mode]
    for key, info in data.LEAGUES.items():
        sport = info.sport.lower().replace(" ", "-")
        for years in blocks(info.seasons, width):
            yield key, sport, years
    for years in blocks(range(2022, 2027), width):
        yield "nba_recent", "basketball", years
