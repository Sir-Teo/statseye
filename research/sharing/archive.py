"""W253. Additional historical dates with independent schedule and score checks."""

import json
import os
import subprocess
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.bridge.archive import prices
from research.combinations.source import write
from research.crossclock.archive import ROOT as EARLY
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import Fetch
from statseye.nba_feeds import ET

from .walk import FREEZE, HERE, ROOT


def events():
    schedules = {k: {} for k in ("nba", "nfl", "nhl")}
    hashes = {}

    def add(s, stamp, teams, eid, total):
        at = datetime.fromisoformat(stamp).astimezone(ET)
        tag = f"{at:%y%b%d}{teams}".upper()
        require(
            "2026-12-11" <= at.date().isoformat() <= "2026-12-13"
            and tag not in schedules[s]
            and at.timestamp() - 93 * 60 > FREEZE,
            "bad calendar " + tag,
        )
        schedules[s][tag] = (str(eid), int(at.timestamp()) - 1800, total)

    for s, league, day in (
        ("nba", "basketball", 11),
        ("nba", "basketball", 12),
        ("nba", "basketball", 13),
        ("nfl", "football", 13),
    ):
        path = ROOT / (s + ("" if day == 13 else str(day)) + ".json")
        url = f"https://site.api.espn.com/apis/site/v2/sports/{league}/{s}/scoreboard?dates=202612{day}"
        if not path.exists():
            require(os.getenv("STATSEYE_OFFLINE") != "1", "missing ESPN archive")
            body = subprocess.check_output(
                ["curl", "-fsSL", "--compressed", "--max-time", "20", url]
            )
            json.loads(body)
            path.write_bytes(body)
        hashes[url] = checksum(path)
        for e in json.loads(path.read_text())["events"]:
            c = e["competitions"][0]["competitors"]
            aliases = {"WSH": "WAS"}
            if s == "nba":
                aliases.update(SA="SAS", NY="NYK", GS="GSW", UTAH="UTA", NO="NOP")
            codes = {k["homeAway"]: k["team"]["abbreviation"] for k in c}
            teams = "".join(aliases.get(codes[k], codes[k]) for k in ("away", "home"))
            require(len(c) == 2 and e["status"]["type"]["completed"], "unfinished game")
            add(s, e["date"], teams, e["id"], sum(int(k["score"]) for k in c))
    path = EARLY / "hockey/2026-12-08.json"
    hashes["nhl"] = checksum(path)
    require(
        hashes["nhl"]
        == json.loads((HERE.parent / "crossclock/hockey.json").read_text())["schedule"][
            "2026-12-08"
        ],
        "NHL calendar drift",
    )
    for day in json.loads(path.read_text())["gameWeek"]:
        if not "2026-12-11" <= day["date"] <= "2026-12-13":
            continue
        for e in day["games"]:
            require(e["gameType"] == 2 and e["gameState"] == "OFF", "NHL game")
            aliases = {"NJD": "NJ", "TBL": "TB", "LAK": "LA", "SJS": "SJ"}
            pair = e["awayTeam"], e["homeTeam"]
            teams = "".join(aliases.get(k["abbrev"], k["abbrev"]) for k in pair)
            add("nhl", e["startTimeUTC"], teams, e["id"], sum(k["score"] for k in pair))
    require(
        {k: len(v) for k, v in schedules.items()} == dict(nba=15, nfl=13, nhl=21), "calendar drift"
    )
    return schedules, hashes


def build(s, games, fetch):
    series = "KX" + s.upper() + "TOTAL"
    page = fetch.get(series_ticker=series, limit=1000, min_close_ts=FREEZE, max_close_ts=1797253200)
    require(not page["cursor"], "unfinished calendar")
    rows = {}
    lines = {k: [] for k in games}
    for r in page["markets"]:
        prefix, tag = r["event_ticker"].split("-")
        k = r["ticker"]
        level = float(r["floor_strike"])
        eid, t, score = games[tag]
        require(
            prefix == series
            and k.startswith(r["event_ticker"] + "-")
            and k not in rows
            and r["status"] == "finalized"
            and r["strike_type"] == "greater"
            and level % 1 == 0.5
            and float(r["settlement_value_dollars"]) == int(score > level),
            "invalid payout or identity " + k,
        )
        rows[k] = dict(cut=t, opened=int(datetime.fromisoformat(r["open_time"]).timestamp()))
        lines[tag].append((level, k))
    tags = sorted(games)
    n, m = len(tags), max(map(len, lines.values()))
    levels = np.full((n, m), np.nan)
    bars = np.full((n, m, len(OFFSETS), 5), np.nan)
    bars[..., 4] = 0
    pos = {}
    keys = np.full((n, m), "", dtype="<U64")
    for i, tag in enumerate(tags):
        require(len(lines[tag]) > 1, "missing ladder")
        for j, (level, k) in enumerate(sorted(lines[tag])):
            require((not j or level > levels[i, j - 1]) and len(k) <= 64, "bad threshold")
            levels[i, j] = level
            keys[i, j] = k
            pos[k] = (i, j)
    for k, r in prices(2027, rows, fetch):
        bars[pos.pop(k)] = matrix(r, k, rows[k]["cut"], rows[k]["opened"], False)
    require(not pos, "missing candle response")
    ids = [games[tag][0] for tag in tags]
    require(len(set(ids)) == n, "duplicate game id")
    cut = np.array([games[tag][1] for tag in tags])
    total = np.array([games[tag][2] for tag in tags])
    paid = np.where(np.isfinite(levels), total[:, None] > levels, np.nan)
    path = ROOT / (s + "_later.npz")
    np.savez_compressed(
        path,
        event=np.array(ids),
        tag=np.array(tags),
        cut=cut,
        level=levels,
        bars=bars,
        paid=paid,
        ticker=keys,
        total=total,
    )
    return dict(games=n, lines=len(rows), sha=checksum(path))


def run():
    pin = json.loads((HERE / "freeze.json").read_text())
    require(pin["coefficients"] == checksum(ROOT / "coefficients.json"), "models not frozen")
    games, sources = events()
    fetch = Fetch()
    fetch.folder = ROOT / "raw"
    fetch.folder.mkdir(exist_ok=True)
    results = {s: build(s, g, fetch) for s, g in games.items()}
    write(ROOT / "sources.json", fetch.hashes)
    write(
        ROOT / "archive.json",
        dict(
            frozen=checksum(HERE / "freeze.json"),
            bars=checksum(ROOT / "sources.json"),
            scores=sources,
            panels=results,
        ),
    )
    print(results)


if __name__ == "__main__":
    run()
