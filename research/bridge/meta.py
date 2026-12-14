"""Inspect coverage without selecting on prices or market settlement."""

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import ROOT as W7
from research.frontier.archive import Fetch
from research.frontier.gamebook import decode
from research.prior.archive import Cache

HERE = Path(__file__).parent
ROOT = Path(".data/bridge")
SERIES = "KXNBASPREAD"


def save(name, obj):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / (name + ".json")).write_text(
        json.dumps(obj, sort_keys=True, allow_nan=False, indent=2) + "\n"
    )


def winners():
    pin = json.loads((HERE.parent / "flow" / "archive.json").read_text())
    require(checksum(W7 / "pair.npz") == pin["panel"], "W7 archive drift")
    return dict(np.load(W7 / "pair.npz"))


def small_spread(r, tag, old):
    if r.get("floor_strike") != 1.5 or r.get("strike_type") != "greater":
        return None
    spec = decode(r, SERIES, tag)
    if spec:
        return spec[2]
    # Earlier "over 1.5" tickers end in 1. Require the literal strike in the terms.
    if (
        not old
        or r["market_type"] != "binary"
        or "more than 1.5 points" not in r["rules_primary"].lower()
    ):
        return None
    suffix = re.fullmatch(re.escape(SERIES + "-" + tag + "-") + r"([A-Z]{3})1", r["ticker"])
    if suffix and suffix[1] in (tag[-3:], tag[-6:-3]):
        return 1 if suffix[1] == tag[-3:] else -1
    return None


def select(d, year):
    old = year == 2026
    if old:
        fetch = Cache(ROOT / "meta")
    else:
        fetch = Fetch()
    ids = {v.split("-")[1]: i for i, v in enumerate(d["ticker"]) if d["year"][i] == year}
    counts = Counter()
    rows = {}
    cursor = ""
    seen = set()
    for _ in range(160):
        params = dict(series_ticker=SERIES, limit=1000)
        if not old:
            params.update(min_close_ts=1792454400, max_close_ts=1797138000)
        if cursor:
            params["cursor"] = cursor
        page = fetch.get(**params)
        for r in page["markets"]:
            series, tag = r["event_ticker"].split("-", 1)
            require(series == SERIES, "unexpected series")
            if tag not in ids:
                continue
            counts["contracts"] += 1
            side = small_spread(r, tag, old)
            if side is None:
                continue
            counts["two"] += 1
            i = ids[tag]
            opened = int(datetime.fromisoformat(r["open_time"]).timestamp())
            if opened > d["cut"][i] + 1200:
                continue
            key = r["ticker"]
            require(key not in rows, "duplicate")
            rows[key] = dict(
                index=int(i),
                cut=int(d["cut"][i]),
                side=side,
                opened=opened,
                payout=r.get("settlement_value_dollars"),
                status=r["status"],
            )
        cursor = page.get("cursor")
        if not cursor:
            break
        require(cursor not in seen, "cursor loop")
        seen.add(cursor)
    require(not cursor, "pagination incomplete")
    pairs = Counter(r["index"] for r in rows.values())
    counts["paired"] = sum(n == 2 for n in pairs.values())
    counts["scheduled"] = len(ids)
    print(year, counts, flush=True)
    save("meta" + str(year), rows)
    return dict(counts=counts, hashes=fetch.hashes, file=checksum(ROOT / f"meta{year}.json"))


if __name__ == "__main__":
    d = winners()
    save("meta", {str(y): select(d, y) for y in (2027, 2026)})
