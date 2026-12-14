"""Reconstruct historical public quotes, without touching the live ledger."""

import gzip
import hashlib
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, load, require
from statseye.exchange import BASE, SERIES
from statseye.nba_feeds import ET, Catalog

ROOT = Path(".data/frontier")
PLAN = "c5b8eea861d05f9d21b5fb5c24d67534545b225b883ca3cfaf9574f03a5a4ddf"


def check():
    require(checksum(Path(__file__).with_name("plan.md")) == PLAN, "D1 plan changed")
    ROOT.mkdir(parents=True, exist_ok=True)


class Fetch:
    def __init__(self):
        self.folder = ROOT / "raw"
        self.folder.mkdir(exist_ok=True)
        self.hashes = {}
        self.after = 0

    def get(self, path="", **params):
        url = BASE + path + "?" + urlencode(params, safe=",")
        key = hashlib.sha256(url.encode()).hexdigest()
        dest = self.folder / (key + ".gz")
        if dest.exists():
            body = gzip.decompress(dest.read_bytes())
        else:
            require(os.getenv("STATSEYE_OFFLINE") != "1", f"missing offline response {key}")
            for attempt in range(6):
                time.sleep(max(0, self.after - time.monotonic()))
                self.after = time.monotonic() + 0.32
                try:
                    with urlopen(url, timeout=30) as r:
                        body = r.read(16 << 20)
                    json.loads(body)
                    break
                except (OSError, ValueError) as e:
                    if attempt == 5 or (
                        isinstance(e, HTTPError) and e.code < 500 and e.code != 429
                    ):
                        raise
                    time.sleep(2 ** (attempt + 1))
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(body, compresslevel=2, mtime=0))
            temp.replace(dest)
        self.hashes[key] = hashlib.sha256(body).hexdigest()
        return json.loads(body)


def events(data, catalog):
    codes = {v: k for k, v in catalog.teams.items()}
    schedule = {}
    for j in np.flatnonzero((data["year"] == 2027) & np.isfinite(data["margin"])):
        tip = datetime.fromtimestamp(data["cut"][j] + 1800, ET)
        name = f"{tip:%y%b%d}{codes[data['away'][j]]}{codes[data['home'][j]]}".upper()
        require(name not in schedule, "ambiguous event")
        schedule[name] = (str(data["event"][j]), int(data["cut"][j]))
    require(len(schedule) == 355, "unexpected game count")
    return schedule


def contracts(fetch, catalog, schedule, counts):
    out = defaultdict(dict)
    for series, stat in SERIES.items():
        cursor = ""
        seen = set()
        for _ in range(100):
            # Window around the replay season. Do not require a particular settlement status.
            page = fetch.get(
                series_ticker=series,
                limit=1000,
                min_close_ts=1792454400,
                max_close_ts=1797138000,
                **({"cursor": cursor} if cursor else {}),
            )
            for r in page["markets"]:
                prefix, tag = r["event_ticker"].split("-", 1)
                if prefix != series or tag not in schedule:
                    counts["outside_schedule"] += 1
                    continue
                event, cut = schedule[tag]
                key = r["ticker"]
                require(key not in seen, "duplicate ticker")
                seen.add(key)
                m = re.fullmatch(r"(.+): ([1-9][0-9]*)\+", r["yes_sub_title"])
                start = r["event_ticker"] + "-"
                if (
                    not m
                    or r["market_type"] != "binary"
                    or r["strike_type"] != "greater"
                    or r["floor_strike"] != int(m[2]) - 0.5
                    or not key.startswith(start)
                    or not key.endswith("-" + m[2])
                    or key[len(start) : len(start) + 3] not in (tag[-6:-3], tag[-3:])
                ):
                    counts["unsupported"] += 1
                    continue
                if datetime.fromisoformat(r["open_time"]).timestamp() > cut:
                    counts["late_open"] += 1
                    continue
                pid = catalog.player(m[1])
                if not pid:
                    counts["unmatched_name"] += 1
                    continue
                out[cut][key] = (event, pid, stat, int(m[2]))
                counts["contracts_" + stat] += 1
            cursor = page["cursor"]
            if not cursor:
                break
        require(not cursor, "metadata pagination")
        print(series, len(seen), counts, flush=True)
    return out


def quote(candles, cut):
    recent = [r for r in candles if cut - 600 < r["end_period_ts"] <= cut]
    if not recent:
        return None
    latest = max(recent, key=lambda r: r["end_period_ts"])
    if sum(r["end_period_ts"] == latest["end_period_ts"] for r in recent) > 1:
        raise ValueError("duplicate latest candle")
    try:
        bid, ask = (float(latest[k]["close_dollars"]) for k in ("yes_bid", "yes_ask"))
    except (TypeError, ValueError, KeyError):
        return None
    if not 0 < bid <= ask < 1:
        return None
    return bid, ask, cut - latest["end_period_ts"]


def main():
    check()
    catalog = Catalog(Path(".data/nba"), 2027)
    schedule = events(load(Path(".data/arena"), "nba"), catalog)
    counts = Counter()
    fetch = Fetch()
    groups = contracts(fetch, catalog, schedule, counts)
    rows = []
    for i, (cut, info) in enumerate(sorted(groups.items())):
        keys = sorted(info)
        for n in range(0, len(keys), 90):
            request = keys[n : n + 90]
            markets = fetch.get(
                "/candlesticks",
                market_tickers=",".join(request),
                start_ts=cut - 600,
                end_ts=cut,
                period_interval=1,
            )["markets"]
            found = set()
            for market in markets:
                key = market["market_ticker"]
                require(key in request and key not in found, "unexpected batch response")
                found.add(key)
                pair = quote(market["candlesticks"], cut)
                if pair:
                    rows.append([*info[key], key, cut, *pair])
                else:
                    counts["no_valid_latest"] += 1
            counts["omitted"] += len(request) - len(found)
        if i % 25 == 0:
            print(i, len(groups), len(fetch.hashes), len(rows), flush=True)
    require(len(rows) > 0, "no data")
    counts["usable"] = len(rows)
    payload = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    (ROOT / "quotes.json").write_bytes(payload)
    info = dict(
        counts=counts,
        plan=PLAN,
        raw=fetch.hashes,
        quotes=hashlib.sha256(payload).hexdigest(),
        catalogs={
            f: checksum(Path(".data/nba") / f)
            for f in ("team_seasons-2027.parquet", "player_seasons-2027.parquet")
        },
    )
    (ROOT / "archive.json").write_text(json.dumps(info, sort_keys=True))
    print(counts, len(fetch.hashes))


if __name__ == "__main__":
    main()
