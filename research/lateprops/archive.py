"""Extend W42 one-minute public player quotes through T−5, with no price selection."""

from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import ROOT as W42
from research.bridge.transfer import build
from research.combinations.source import write
from research.flow.archive import matrix
from research.frontier.archive import Fetch

ROOT = Path(".data/lateprops")
HERE = Path(__file__).parent


def fetch():
    a = build(True)
    with np.load(W42 / "players.npz") as f:
        tickers = f["tickers"]
    i, j = np.nonzero(tickers != "")
    keys = tickers[i, j]
    cut = a["cut"][i]
    require(len(set(keys)) == len(keys) == 84855, "ticker identity")
    client = Fetch()
    client.folder = ROOT / "raw"
    client.folder.mkdir(exist_ok=True, parents=True)
    buf = np.full((len(keys), 26, 5), np.nan)
    count = 0
    for t in np.unique(cut):
        rows = np.flatnonzero(cut == t)
        for start in range(0, len(rows), 90):
            ix = rows[start : start + 90]
            batch = keys[ix]
            response = client.get(
                "/candlesticks",
                market_tickers=",".join(batch),
                start_ts=int(t) - 60,
                end_ts=int(t) + 1500,
                period_interval=1,
            )
            lookup = {r["market_ticker"]: r for r in response["markets"]}
            require(
                len(lookup) == len(response["markets"]) and set(batch) == set(lookup),
                "incomplete batch",
            )
            for k in ix:
                key = keys[k]
                buf[k] = matrix(lookup[key], key, t, t - 60, False)[63:]
            count += 1
            if count == 1 or count % 50 == 0:
                print(count, ix[-1] + 1, flush=True)
    old = a["bars"][i, j, -1]
    mismatch = ~np.isclose(buf[:, 0], old, rtol=0, atol=1e-12, equal_nan=True)
    print("overlap differences", mismatch.sum(0), flush=True)
    file = ROOT / "bars.npz"
    np.savez_compressed(file, i=i, j=j, bars=buf, ticker=keys)
    write(ROOT / "sources.json", client.hashes)
    write(
        ROOT / "archive.json",
        dict(
            upstream=checksum(W42 / "players.npz"),
            sources=checksum(ROOT / "sources.json"),
            panel=checksum(file),
            markets=len(keys),
            batches=count,
            overlap=mismatch.sum(0).tolist(),
        ),
    )


if __name__ == "__main__":
    fetch()
