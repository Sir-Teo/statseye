"""Fetch one public batch per common T-30 decision window. No outcome fields requested."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.frontier.archive import Fetch

ROOT = Path(".data/tight")
HERE = Path(__file__).parent
D1 = Path(".data/frontier")


def previous():
    ref = json.loads((HERE.parent / "frontier/results.json").read_text())
    path = D1 / "kalshi.npz"
    require(checksum(path) == ref["evidence"][path.name], "D1 drift")
    with np.load(path) as d:
        return dict(d)


def batches(d):
    for cut in sorted(np.unique(d["cut"])):
        keys = sorted(d["ticker"][d["cut"] == cut])
        for j in range(0, len(keys), 90):
            yield int(cut), keys[j : j + 90]


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    fetch = Fetch()
    fetch.folder = ROOT / "raw"
    fetch.folder.mkdir(exist_ok=True)
    archive = []
    d = previous()
    for i, (cut, keys) in enumerate(batches(d)):
        before = len(fetch.hashes)
        markets = fetch.get(
            "/candlesticks",
            market_tickers=",".join(keys),
            start_ts=cut - 4200,
            end_ts=cut + 1500,
            period_interval=1,
        )["markets"]
        require(len(fetch.hashes) == before + 1, "duplicate batch")
        actual = [r["market_ticker"] for r in markets]
        require(len(actual) == len(set(actual)) and set(actual) <= set(keys), "wrong tickers")
        key = next(reversed(fetch.hashes))
        archive.append([cut, key, fetch.hashes[key], len(keys), len(actual)])
        if i % 25 == 0:
            print(i, len(markets), flush=True)
    (ROOT / "archive.json").write_text(json.dumps(archive))
    print(len(archive), sum(r[3] for r in archive), sum(r[4] for r in archive))


if __name__ == "__main__":
    run()
