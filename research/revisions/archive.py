"""Collect per-minute teammate quotes for the fixed historical choices."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.execution.bars import parse
from research.frontier.archive import Fetch
from research.prior.archive import Cache

from .select import HERE, ROOT, save

TIMES = np.arange(-13, 11)


def selections():
    pin = json.loads((HERE / "selection.json").read_text())
    require(
        checksum(ROOT / "picks.json") == pin["selections"]
        and checksum(HERE / "plan.md") == pin["plan"],
        "selection drift",
    )
    data = json.loads((ROOT / "picks.json").read_text())
    return data["reports"], data["rows"]


def terminal(key, data):
    require(key == data.get("ticker", data.get("market_ticker")), "wrong market")
    lookup = {}
    for r in data["candlesticks"]:
        t = r["end_period_ts"]
        require(t not in lookup and t % 60 == 0, "duplicate minute")
        lookup[t] = parse(r)[0]
    return lookup


def run():
    reports, rows = selections()
    old = Cache(ROOT / "old", delay=0.25)
    recent = Fetch()
    recent.folder = ROOT / "recent"
    recent.folder.mkdir(exist_ok=True)
    books = {}
    for year in (2026, 2027):
        groups = {}
        for r in rows:
            spec = reports[r["b"]]
            if spec["year"] == year:
                groups.setdefault(spec["tip"], set()).add(r["ticker"])
        for tip, keys in sorted(groups.items()):
            options = dict(start_ts=tip - 103 * 60, end_ts=tip - 300, period_interval=1)
            if year == 2026:
                for k in sorted(keys):
                    require(k not in books, "repeated ticker")
                    books[k] = terminal(k, old.get("/" + k + "/candlesticks", **options))
                    if len(books) % 100 == 0:
                        print(len(books), flush=True)
            else:
                for i in range(0, len(keys), 90):
                    batch = sorted(keys)[i : i + 90]
                    response = recent.get(
                        "/candlesticks", market_tickers=",".join(batch), **options
                    )
                    got = {m["market_ticker"]: m for m in response["markets"]}
                    require(
                        len(got) == len(response["markets"]) and set(got) == set(batch),
                        "incomplete batch",
                    )
                    for k in batch:
                        require(k not in books, "repeated ticker")
                        books[k] = terminal(k, got[k])
    prices = np.full((len(rows), len(TIMES), 2), np.nan)
    seen = np.zeros(prices.shape[:2], bool)
    for i, r in enumerate(rows):
        lookup = books[r["ticker"]]
        ts = reports[r["b"]]["ts"]
        for j, t in enumerate(ts + 60 * TIMES):
            if t in lookup:
                seen[i, j] = True
                prices[i, j] = lookup[t]
    np.savez(ROOT / "bars.npz", ticker=[r["ticker"] for r in rows], seen=seen, prices=prices)
    result = dict(
        sources=save("sources", dict(old=old.hashes, recent=recent.hashes)),
        bars=checksum(ROOT / "bars.npz"),
        tickers=len(books),
        n=len(rows),
    )
    save("archive", result)
    print(result)


if __name__ == "__main__":
    run()
