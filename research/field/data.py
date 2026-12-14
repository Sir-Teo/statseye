"""W323. Freeze a scored NFL calendar and all play archives."""

import csv
import os
import time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

from research.arena.data import checksum, require
from research.combinations.source import write
from research.crossclock.football import CSV
from statseye.nba_feeds import ET

ROOT = Path(".data/field")
HERE = Path(__file__).parent
PLAN = "21e1f3082214f2b7e8fdef8dd4e75ab7efd545ea68e810d118159f7375ea2604"
SOURCE = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_"
YEARS = range(2010, 2027)


def schedule():
    require(checksum(HERE / "plan.md") == PLAN, "study changed")
    pin = next(
        line.split()[0]
        for line in (HERE.parent / "trials.sha256").read_text().splitlines()
        if line.endswith("  nfl.csv")
    )
    require(checksum(CSV) == pin, "schedule changed")
    games = {}
    with CSV.open() as f:
        for r in csv.DictReader(f):
            year = int(r["season"])
            if year not in YEARS or not r["home_score"] or r["gameday"] > "2026-12-10":
                continue
            t = datetime.strptime(r["gameday"] + " " + r["gametime"], "%Y-%m-%d %H:%M").replace(
                tzinfo=ET
            )
            key = r["game_id"]
            require(key not in games, "duplicate fixture")
            games[key] = dict(
                year=year,
                home=r["home_team"],
                away=r["away_team"],
                tip=int(t.timestamp()),
                h=int(r["home_score"]),
                a=int(r["away_score"]),
                spread=float(r["spread_line"]),
                neutral=r["location"] != "Home",
            )
    require(len(games) == 4557, "fixture count")
    return dict(sorted(games.items(), key=lambda item: (item[1]["tip"], item[0])))


def source(year):
    return ROOT / f"{year}.parquet"


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    games = schedule()
    pins = {}
    for year in YEARS:
        path = source(year)
        if not path.exists():
            require(os.environ.get("STATSEYE_OFFLINE") != "1", f"missing year {year}")
            for attempt in range(4):
                try:
                    with urlopen(SOURCE + str(year) + ".parquet", timeout=45) as r:
                        raw = r.read(80 << 20)
                    require(raw[:4] == raw[-4:] == b"PAR1", "bad parquet")
                    break
                except (OSError, ValueError):
                    if attempt == 3:
                        raise
                    time.sleep(2**attempt)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(path)
            time.sleep(0.35)
        pins[str(year)] = checksum(path)
        print(year, path.stat().st_size, flush=True)
    write(ROOT / "data.json", dict(plan=PLAN, n=len(games), calendar=checksum(CSV), files=pins))


if __name__ == "__main__":
    run()
