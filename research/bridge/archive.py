"""Fetch and validate small-spread histories, preserving missing minutes."""

import json
from collections import Counter

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import Fetch
from research.prior.archive import Cache
from research.walkforward.longrun import sample

from .meta import HERE, ROOT, save, winners


def batches(rows):
    first = last = 0
    group = {}
    for k in sorted(rows, key=lambda x: (rows[x]["cut"], x)):
        t = rows[k]["cut"]
        if group and (len(group) >= 90 or (len(group) + 1) * (89 + (t - first) // 60) > 9300):
            yield group, first, last
            group = {}
        if not group:
            first = t
        group[k] = rows[k]
        last = t
    if group:
        yield group, first, last


def prices(year, rows, fetch):
    if year == 2026:
        for j, (key, meta) in enumerate(sorted(rows.items(), key=lambda p: p[1]["cut"])):
            t = meta["cut"]
            r = fetch.get(
                "/" + key + "/candlesticks", start_ts=t - 3780, end_ts=t + 1500, period_interval=1
            )
            yield key, r
            if j % 50 == 0:
                print(year, j + 1, flush=True)
        return
    for j, (group, left, right) in enumerate(batches(rows)):
        obj = fetch.get(
            "/candlesticks",
            market_tickers=",".join(group),
            start_ts=left - 3780,
            end_ts=right + 1500,
            period_interval=1,
        )
        keys = [r["market_ticker"] for r in obj["markets"]]
        require(len(set(keys)) == len(keys) and set(keys) == set(group), "batch mismatch")
        for r in obj["markets"]:
            key = r["market_ticker"]
            t = rows[key]["cut"]
            r["candlesticks"] = [
                b for b in r["candlesticks"] if t - 3780 <= b["end_period_ts"] <= t + 1500
            ]
            yield key, r
        if j % 10 == 0:
            print(year, j + 1, flush=True)


def run(year):
    d = winners()
    games = sample()
    lookup = dict(zip(games["event"], games["margin"], strict=True))
    pin = json.loads((HERE / "meta.json").read_text())[str(year)]
    file = ROOT / f"meta{year}.json"
    require(checksum(file) == pin["file"], "metadata changed")
    rows = json.loads(file.read_text())
    fetch = Cache(ROOT / "old", delay=0.25) if year == 2026 else Fetch()
    if year == 2027:
        fetch.folder = ROOT / "recent"
        fetch.folder.mkdir(exist_ok=True)
    bars = np.full((len(d["cut"]), 2, len(OFFSETS), 5), np.nan)
    bars[..., 4] = 0
    payout = np.full(bars.shape[:2], np.nan)
    keys = np.full(payout.shape, "", dtype="<U64")
    count = Counter()
    for k, r in prices(year, rows, fetch):
        meta = rows[k]
        i, s = meta["index"], meta["side"]
        j = int(s < 0)
        margin = lookup[d["event"][i]]
        require(
            d["year"][i] == year
            and meta["cut"] == d["cut"][i]
            and len(k) <= 64
            and k.split("-")[1] == d["ticker"][i].split("-")[1]
            and meta["status"] == "finalized"
            and not keys[i, j]
            and np.isfinite(margin)
            and d["paid"][i] == int(margin > 0)
            and float(meta["payout"]) == int(s * margin > 1.5),
            "bad settlement or identity " + k,
        )
        bars[i, j] = matrix(r, k, meta["cut"], meta["opened"], False)
        payout[i, j] = float(meta["payout"])
        keys[i, j] = k
        count["contracts"] += 1
        count["observed"] += int(np.isfinite(bars[i, j, :, 0]).any())
    require(count["contracts"] == len(rows), "missing bars")
    where = np.flatnonzero(d["year"] == year)
    dest = ROOT / f"panel{year}.npz"
    np.savez(dest, idx=where, spread=bars[where], payout=payout[where], keys=keys[where])
    save(f"sources{year}", fetch.hashes)
    result = dict(
        plan=checksum(HERE / "plan.md"),
        coverage=checksum(HERE / "coverage.md"),
        winners=checksum(HERE.parent / "flow/archive.json"),
        meta=checksum(HERE / "meta.json"),
        sources=checksum(ROOT / f"sources{year}.json"),
        panel=checksum(dest),
        count=count,
    )
    save(f"archive{year}", result)
    print(year, result, flush=True)


if __name__ == "__main__":
    import sys

    run(int(sys.argv[1]))
