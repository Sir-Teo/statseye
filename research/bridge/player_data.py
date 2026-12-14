"""Recover the complete D1 price ladder before selecting on any subsequent quote."""

import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np

from research.arena.data import checksum, load, require
from research.flow.archive import matrix
from research.frontier.archive import ROOT as BASE
from research.frontier.archive import Catalog, Fetch, contracts, events, quote

from .meta import HERE, ROOT, save


def build():
    ref = json.loads((HERE.parent / "frontier/results.json").read_text())["evidence"]
    require(checksum(BASE / "archive.json") == ref["archive.json"], "D1 drift")
    pin = json.loads((BASE / "archive.json").read_text())
    for k, sha in pin["catalogs"].items():
        require(checksum(BASE.parent / "nba" / k) == sha, "catalog drift")
    require(checksum(BASE / "quotes.json") == pin["quotes"], "D1 labels")
    expected = {r[4]: r for r in json.loads((BASE / "quotes.json").read_text())}
    catalog = Catalog(BASE.parent / "nba", 2027)
    schedule = events(load(BASE.parent / "arena", "nba"), catalog)
    fetch = Fetch()
    info = contracts(fetch, catalog, schedule, Counter())
    opened = {}
    for key in fetch.hashes:
        for r in json.loads(gzip.decompress((BASE / "raw" / (key + ".gz")).read_bytes()))[
            "markets"
        ]:
            opened[r["ticker"]] = datetime.fromisoformat(r["open_time"]).timestamp()
    rows = defaultdict(dict)
    checked = 0
    for cut, items in sorted(info.items()):
        keys = sorted(items)
        for j in range(0, len(keys), 90):
            subset = keys[j : j + 90]
            data = fetch.get(
                "/candlesticks",
                market_tickers=",".join(subset),
                start_ts=cut - 600,
                end_ts=cut,
                period_interval=1,
            )["markets"]
            require(
                len(data) == len(subset) and {v["market_ticker"] for v in data} == set(subset),
                "missing ticker",
            )
            for r in data:
                k = r["market_ticker"]
                event, pid, stat, threshold = items[k]
                pair = quote(r["candlesticks"], cut)
                if pair:
                    require(expected[k] == [*items[k], k, cut, *pair], "D1 quote drift")
                    checked += 1
                else:
                    require(k not in expected, "unverified D1 quote")
                group = rows[cut, event, pid, stat]
                require(threshold not in group, "duplicate strike")
                group[threshold] = (k, matrix(r, k, cut, opened[k], False)[53:64])
    require(checked == len(expected) and pin["raw"] == fetch.hashes, "different archive")
    width = max(map(len, rows.values()))
    n = len(rows)
    bars = np.full((n, width, 11, 5), np.nan)
    bars[..., 4] = 0
    levels = np.empty((n, width))
    tickers = np.full((n, width), "", dtype="<U80")
    cuts, ids, stats = [], [], []
    for i, ((cut, event, _, stat), entries) in enumerate(sorted(rows.items())):
        cuts.append(cut)
        ids.append(event)
        stats.append(stat)
        levels[i] = max(entries) + np.arange(width) + 1
        for j, (threshold, (ticker, b)) in enumerate(sorted(entries.items())):
            require(len(ticker) <= 80, "truncated ticker")
            levels[i, j] = threshold - 0.5
            bars[i, j] = b
            tickers[i, j] = ticker
    out = ROOT / "players.npz"
    np.savez_compressed(
        out, cut=cuts, event=ids, stat=stats, bars=bars, levels=levels, tickers=tickers
    )
    report = dict(
        groups=n,
        width=width,
        contracts=int((tickers != "").sum()),
        verified=checked,
        panel=checksum(out),
        archive=ref["archive.json"],
        plan=checksum(HERE / "props.md"),
    )
    require(report["contracts"] == 84855, "wrong panel")
    save("players", report)
    print(report)


if __name__ == "__main__":
    build()
