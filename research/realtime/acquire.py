"""W310. Public historical snapshots, cached separately from every live worker."""

import gzip
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import winners
from research.combinations.source import write
from research.frontier.archive import Fetch

ROOT = Path(".data/realtime")
HERE = Path(__file__).parent
DESIGN = "0c3505d23fd322b0a51b76ff539bf47658f330da8b8780954ca502c364e656b2"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
ALIAS = dict(UTAH="UTA", NO="NOP", SA="SAS", NY="NYK", GS="GSW", WSH="WAS", PHO="PHX")
ET = ZoneInfo("America/New_York")


def schedule(year=2027):
    w = winners()
    rows = {}
    for i in np.flatnonzero(w["year"] == year):
        key = w["ticker"][i]
        t = int(w["cut"][i]) + 1800
        day = datetime.fromtimestamp(t, ET).strftime("%Y%m%d")
        tag = key.split("-")[1]
        rows[str(w["event"][i])] = dict(
            tip=t,
            day=day,
            home=tag[-3:],
            away=tag[-6:-3],
            ticker=str(key),
            inverse=str(w["away"][i]),
            paid=int(w["paid"][i]),
        )
    require(len(rows) == {2027: 355, 2026: 1229}[year], "schedule changed")
    return rows


def get(key, pins):
    dest = ROOT / "plays" / (key + ".gz")
    if dest.is_file():
        raw = gzip.decompress(dest.read_bytes())
    else:
        require(os.getenv("STATSEYE_OFFLINE") != "1", f"missing {key}")
        url = ESPN + ("summary?event=" + key if len(key) == 9 else "scoreboard?dates=" + key)
        for attempt in range(5):
            time.sleep(0.32 if not attempt else 2**attempt)
            try:
                with urlopen(url, timeout=20) as f:
                    raw = f.read(8 << 20)
                json.loads(raw)
                break
            except (ValueError, OSError) as e:
                if attempt == 4 or isinstance(e, HTTPError) and e.code < 500 and e.code != 429:
                    raise
        tmp = dest.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(raw, compresslevel=2, mtime=0))
        tmp.replace(dest)
    pins[key] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


def identity(e):
    return {
        r["homeAway"]: ALIAS.get(r["team"]["abbreviation"], r["team"]["abbreviation"])
        for r in e["competitions"][0]["competitors"]
    }


def summaries(rows):
    (ROOT / "plays").mkdir(parents=True, exist_ok=True)
    pins = {}
    count = 0
    for day in sorted({v["day"] for v in rows.values()}):
        board = get(day, pins)
        for event, r in rows.items():
            if r["day"] != day:
                continue
            matches = [
                e for e in board["events"] if identity(e) == dict(home=r["home"], away=r["away"])
            ]
            if len(matches) != 1:
                print(
                    "Missing",
                    day,
                    event,
                    r["ticker"],
                    [e["shortName"] for e in board["events"]],
                    flush=True,
                )
                continue
            e = matches[0]
            r.update(id=e["id"], start=int(datetime.fromisoformat(e["date"]).timestamp()))
            j = get(e["id"], pins)
            require(j["header"]["id"] == e["id"], "wrong game")
            count += 1
        print(day, count, flush=True)
    return pins


def markets(rows):
    f = Fetch()
    f.folder = ROOT / "bars"
    f.folder.mkdir(parents=True, exist_ok=True)
    days = sorted({v["day"] for v in rows.values()})
    for day in days:
        games = [r for r in rows.values() if r["day"] == day]
        while games:
            group = games[:4]
            while (
                len(group) > 1
                and (241 + (max(g["tip"] for g in group) - min(g["tip"] for g in group)) // 60)
                * 2
                * len(group)
                > 5000
            ):
                group.pop()
            games = games[len(group) :]
            keys = sorted(k for g in group for k in (g["ticker"], g["inverse"]))
            start = min(g["tip"] for g in group)
            stop = max(g["tip"] for g in group) + 4 * 3600
            require((1 + (stop - start) // 60) * len(keys) <= 5000, "batch size")
            response = f.get(
                "/candlesticks",
                market_tickers=",".join(keys),
                start_ts=start,
                end_ts=stop,
                period_interval=1,
            )
            require(sorted(v["market_ticker"] for v in response["markets"]) == keys, "wrong market")
        print(day, len(f.hashes), flush=True)
    return f.hashes


def run(stage):
    require(checksum(HERE / "plan.md") == DESIGN, "protocol drift")
    rows = schedule()
    if stage == "games":
        p = summaries(rows)
        write(ROOT / "games.json", dict(rows=rows, pins=p, plan=DESIGN))
    elif stage == "bars":
        write(ROOT / "bars.json", dict(pins=markets(rows), plan=DESIGN))
    else:
        raise ValueError("invalid stage")


if __name__ == "__main__":
    import sys

    run(sys.argv[1])
