"""W248. Independently match NHL week schedules to full-game totals."""

import json
import os
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from research.arena.data import checksum, require
from research.frontier.archive import Fetch
from statseye.nba_feeds import ET

from .archive import HERE, ROOT
from .football import collect


def verify():
    for line in (HERE / "hockey.md").read_text().splitlines()[-2:]:
        digest, path = line.split()
        require(checksum(Path(path)) == digest, "model drift")


def schedule(folder):
    games = {}
    hashes = {}
    first, last = date(2026, 10, 20), date(2026, 12, 10)
    for week in range(8):
        day = first + timedelta(days=7 * week)
        path = folder / f"{day}.json"
        if not path.exists():
            require(os.getenv("STATSEYE_OFFLINE") != "1", "missing NHL schedule")
            body = subprocess.check_output(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--retry",
                    "3",
                    "--max-time",
                    "25",
                    f"https://api-web.nhle.com/v1/schedule/{day}",
                ]
            )
            json.loads(body)
            path.write_bytes(body)
        hashes[str(day)] = checksum(path)
        days = json.loads(path.read_text())["gameWeek"]
        require(
            [d["date"] for d in days] == [str(day + timedelta(days=i)) for i in range(7)],
            "NHL week",
        )
        for d in days:
            if date.fromisoformat(d["date"]) > last:
                continue
            for g in d["games"]:
                if g["gameType"] != 2:
                    continue
                at = datetime.fromisoformat(g["startTimeUTC"]).astimezone(ET)
                away, home = g["awayTeam"], g["homeTeam"]
                aliases = {"NJD": "NJ", "TBL": "TB", "LAK": "LA", "SJS": "SJ"}
                teams = "".join(aliases.get(t["abbrev"], t["abbrev"]) for t in (away, home))
                tag = f"{at:%y%b%d}{teams}".upper()
                require(
                    at.date().isoformat() == d["date"]
                    and g["gameState"] == "OFF"
                    and tag not in games,
                    "invalid game " + tag,
                )
                games[tag] = (
                    str(g["id"]),
                    int(at.timestamp()) - 1800,
                    away["score"] + home["score"],
                )
    require(len({v[0] for v in games.values()}) == len(games), "duplicate game")
    return games, hashes


def run():
    verify()
    fetch = Fetch()
    fetch.folder = ROOT / "hockey"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    games, pins = schedule(fetch.folder)
    collect(fetch, "hockey", games, "KXNHLTOTAL", "hockey.md", schedule=pins)


if __name__ == "__main__":
    run()
