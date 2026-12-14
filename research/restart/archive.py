"""W565–566. Price-independent deadlines and pinned third-quarter candles."""

import json
import sys
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.execution.bars import parse
from research.frontier.archive import Fetch
from research.intermission import archive, market
from statseye.feedclock import FeedClock

HERE = Path(__file__).parent
ROOT = Path(".data/restart")
PLAN = "fc3365a9a76ebf5e94f171b73203cf0983a16f26cf8e56bb203f152344fc4284"
HORIZONS = (0, 4, 9)


def verify():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")


def restart(seq, end, half):
    stamps = []
    for i, p in enumerate(seq):
        t = archive.timestamp(p)
        if t is None:
            return None
        stamps.append(t)
        if i > end and p["period"]["number"] > 2:
            if p["period"]["number"] != 3:
                return None
            release = FeedClock(stamps).released[-1]
            if not half < release <= half + 2700:
                return None
            return i, 60 * (int((release + 30) // 60) + 1)
    return None


def clocks():
    verify()
    rows = {}
    for prefix in ("previous_", ""):
        for event, _, body in archive.summaries(prefix):
            seq = body["plays"]
            obs = archive.marker(seq)
            if obs is None:
                continue
            end, half = obs
            start = restart(seq, end, half)
            if start is None:
                continue
            i, cut = start
            require(restart(seq[: i + 1], end, half) == start and event not in rows, "marker drift")
            after = min(
                (
                    archive.timestamp(p)
                    for p in seq[i + 1 :]
                    if p["period"]["number"] >= 4 and p.get("wallclock")
                ),
                default=0,
            )
            rows[event] = dict(half=half, first=i, cut=cut, after=after)
    write(ROOT / "clocks.json", rows)


def universe():
    verify()
    _, _, d = market.link()
    require(len(set(d["ticker"])) == len(d["event"]) == 77153, "contract drift")
    rows = json.loads((ROOT / "clocks.json").read_text())
    at = np.array([rows.get(k, {}).get("cut", 0) for k in d["event"]])
    require(
        all(
            k not in rows or rows[k]["half"] == t for k, t in zip(d["event"], d["cut"], strict=True)
        ),
        "issue drift",
    )
    use = market.choose(d, np.ones(len(at), bool), abs(d["role"] - 0.5))
    return d, at, use


def batches(at):
    order = np.argsort(at, kind="stable")
    start = 0
    while start < len(order):
        end = min(start + 96, len(order))
        while at[order[end - 1]] - at[order[start]] > 36 * 60:
            end -= 1
        yield order[start:end]
        start = end


def extract(bars, cut):
    table = np.full((15, 5), np.nan)
    seen = set()
    for bar in bars:
        t = bar["end_period_ts"]
        require(t % 60 == 0 and t not in seen, "duplicate or off-grid candle")
        seen.add(t)
        j = (t - cut) // 60
        if 0 <= j < len(table):
            close, worst, volume = parse(bar)
            require(not volume < 0, "negative volume")
            table[j] = *close, *worst, volume
    return table


def collect(group):
    require(group in ("primary", "rest"), "unknown cohort")
    d, at, primary = universe()
    loc = np.flatnonzero((at > 0) & (primary if group == "primary" else ~primary))
    tickers = d["ticker"][loc]
    cuts = at[loc]
    table = np.full((len(loc), 15, 5), np.nan)
    client = Fetch()
    client.folder = ROOT / "raw"
    client.folder.mkdir(exist_ok=True)
    print(group, len(loc), len(set(d["event"][loc])), flush=True)
    missing = []
    for n, ix in enumerate(batches(cuts)):
        keys = tickers[ix]
        data = client.get(
            "/candlesticks",
            market_tickers=",".join(keys),
            start_ts=int(cuts[ix].min() - 60),
            end_ts=int(cuts[ix].max() + 14 * 60),
            period_interval=1,
        )
        books = {r["market_ticker"]: r for r in data["markets"]}
        require(len(books) == len(data["markets"]) and set(books) <= set(keys), "bad response")
        for j in ix:
            if tickers[j] not in books:
                missing.append(str(tickers[j]))
            else:
                table[j] = extract(books[tickers[j]]["candlesticks"], cuts[j])
        if n % 40 == 0:
            print(n, flush=True)
    path = ROOT / (group + ".npz")
    np.savez_compressed(path, loc=loc, tickers=tickers, cuts=cuts, table=table)
    write(ROOT / (group + "-sources.json"), client.hashes)
    write(
        ROOT / (group + ".json"),
        dict(
            plan=PLAN,
            inputs=checksum(market.HERE / "archive.json"),
            clocks=checksum(ROOT / "clocks.json"),
            file=checksum(path),
            n=len(loc),
            missing=missing,
            batches=len(client.hashes),
            sources=checksum(ROOT / (group + "-sources.json")),
        ),
    )
    print(group, "complete", len(client.hashes), flush=True)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    for arg in sys.argv[1:]:
        if arg == "clocks":
            clocks()
        else:
            collect(arg)
