"""Fetch results, save tomorrow's forecasts in every league of the plan, and score past ones.

    python -m research.freeze.matchday fetch
    python -m research.freeze.matchday save research/freeze/rounds
    python -m research.freeze.matchday grade research/freeze/rounds [more folders]

Results go to .data/freeze, outside version control. Finished seasons are downloaded once.
"""

import argparse
import csv
import json
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from statseye.core import canonical

from . import compare

DATA = Path(".data/freeze")
NFL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
NHL = "https://api-web.nhle.com/v1/schedule/"
GERMANY = "https://api.openligadb.de/getmatchdata/"
# The sport, and the first season of history by the year it starts. Germany's third league is left
# out because its source lacks many scores of 2022-23.
LEAGUES = {
    "nfl": ("american-football", 2015),
    "nhl": ("ice-hockey", 2021),
    "bl1": ("soccer", 2015),
    "bl2": ("soccer", 2015),
}


def _get(url, tries=4):
    for n in range(tries):
        try:
            with urlopen(Request(url, headers={"User-Agent": "statseye"}), timeout=60) as f:
                return f.read()
        except (URLError, TimeoutError):
            if n == tries - 1:
                raise
            time.sleep(2**n)


def season_of(day):
    """The year in which a winter season starts. New ones are listed from July."""
    return day.year - (day.month < 7)


def nhl_games(weeks, year):
    """One row for each regular-season or playoff game. Only final scores are kept."""
    rows = {}
    for day in (d for week in weeks for d in week["gameWeek"]):
        for g in day["games"]:
            if g["gameType"] not in (2, 3) or g["season"] != year * 10001 + 1:
                continue
            home, away = g["homeTeam"], g["awayTeam"]
            final = g["gameState"] in ("OFF", "FINAL")
            # A postponed game has no result and no date to forecast.
            if not final and g["gameScheduleState"] != "OK":
                continue
            score = (home["score"], away["score"]) if final else ("", "")
            sides = home["abbrev"], away["abbrev"]
            rows[g["id"]] = (day["date"], year, *sides, *score, int(g["neutralSite"]))
    return sorted(rows.values(), key=lambda r: r[:4])


def german_games(matches, year):
    """One row for each match, with the score after 90 minutes."""
    rows = []
    for m in matches:
        score = "", ""
        if m["matchIsFinished"]:
            ends = [r for r in m["matchResults"] if r["resultTypeKind"] == "After90Minutes"]
            if len(ends) != 1:
                raise ValueError(f"No single final score for match {m['matchID']}")
            score = ends[0]["pointsTeam1"], ends[0]["pointsTeam2"]
        # Names, as two clubs have more than one identifier.
        sides = m["team1"]["teamName"], m["team2"]["teamName"]
        rows.append((m["matchDateTime"][:10], year, *sides, *score, 0))
    return sorted(rows, key=lambda r: r[:4])


def _season(league, year, today):
    """The rows of one season, from the copy on disk once it is over."""
    kept = DATA / "seasons" / f"{league}-{year}.json"
    if kept.exists():
        return json.loads(kept.read_text("utf-8"))
    if league == "nhl":
        first, last = date(year, 9, 15), min(date(year + 1, 7, 1), today + timedelta(days=7))
        weeks = [first + timedelta(days=7 * n) for n in range((last - first).days // 7 + 1)]
        with ThreadPoolExecutor(4) as pool:
            rows = nhl_games(pool.map(lambda d: json.loads(_get(f"{NHL}{d}")), weeks), year)
    else:
        rows = german_games(json.loads(_get(f"{GERMANY}{league}/{year}")), year)
    if year < season_of(today):
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def fetch(today):
    DATA.mkdir(parents=True, exist_ok=True)
    for league, (_, since) in LEAGUES.items():
        path = DATA / f"{league}.csv"
        if league == "nfl":
            source = DATA / "nflverse.csv"
            source.write_bytes(_get(NFL))
            path.unlink(missing_ok=True)
            compare.nfl(source, path, since)
        else:
            years = range(since, season_of(today) + 1)
            rows = [r for year in years for r in _season(league, year, today)]
            with path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(compare.FIELDS)
                writer.writerows(rows)
        print(f"{league} {len(path.read_text('utf-8').splitlines()) - 1} games")


def _save(league, folder, now):
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    rows = compare._read(DATA / f"{league}.csv")
    path = folder / f"{league}-{tomorrow}.json"
    if path.exists() or not any(r["date"] == tomorrow for r in rows):
        return f"{league} nothing to save for {tomorrow}"
    record = compare.issue(rows, LEAGUES[league][0], now, last=tomorrow)
    with path.open("x", encoding="utf-8") as f:
        f.write(canonical(record) + "\n")
    return f"{league} saved {len(record['games'])} games for {tomorrow}"


def save(folder, now):
    """One new file for each league that plays tomorrow (UTC). Saved files are never replaced."""
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        for said in pool.map(partial(_save, folder=folder, now=now), LEAGUES):
            print(said)


def grade(folders):
    """Score each sport on its own, with the leagues of a sport together."""
    paths = [p for folder in folders for p in sorted(folder.glob("*.json"))]
    records = [compare.load(p.read_text("utf-8")) for p in paths]
    print("Interim. Nothing is decided before the review in plan.md.")
    for sport in sorted({r["sport"] for r in records}):
        names = [name for name, (s, _) in LEAGUES.items() if s == sport]
        rows = [r for name in names for r in compare._read(DATA / f"{name}.csv")]
        print(f"\n## {sport}")
        compare._show(compare.grade(rows, [r for r in records if r["sport"] == sport]))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch")
    commands.add_parser("save").add_argument("folder", type=Path)
    commands.add_parser("grade").add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    now = datetime.now(UTC)
    if args.command == "fetch":
        fetch(now.date())
    elif args.command == "save":
        save(args.folder, now)
    else:
        grade(args.folders)


if __name__ == "__main__":
    main()
