"""Fetch the historical starting assignments used for L1. No live ledger writes."""

import json
from pathlib import Path
from time import sleep
from urllib.request import urlopen

import duckdb


def main():
    folder = Path(".data/lineups")
    folder.mkdir(exist_ok=True)
    dates = duckdb.sql("""
        SELECT DISTINCT game_date FROM '.data/nba/schedule-2027.parquet'
        WHERE game_id LIKE '002%' AND game_date <= DATE '2026-12-11'
        ORDER BY 1
    """).fetchall()
    for (day,) in dates:
        path = folder / f"{day:%Y%m%d}.json"
        if path.exists():
            continue
        url = f"https://stats.nba.com/js/data/leaders/00_daily_lineups_{day:%Y%m%d}.json"
        with urlopen(url, timeout=12) as f:
            body = f.read()
        if not json.loads(body)["games"]:
            raise ValueError(f"missing lineup {day}")
        with path.open("xb") as out:
            out.write(body)
        sleep(0.5)
    print(len(dates), "dates")


if __name__ == "__main__":
    main()
