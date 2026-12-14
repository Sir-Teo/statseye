"""Resumable transfer of selected pregame quotes, without touching the live processes."""

import json
from collections import Counter
from datetime import UTC, datetime

from research.arena.data import checksum, require

from .archive import HERE, ROOT, Cache


def quotes(data, ticker, cut):
    require(data["ticker"] == ticker, "ticker mismatch")
    book = {}
    seen = set()
    for bar in data["candlesticks"]:
        t = bar["end_period_ts"]
        require(cut - 180 <= t <= cut + 300 and t not in seen, "bad candle boundary")
        seen.add(t)
        try:
            bid, ask = [float(bar[k]["close"]) for k in ("yes_bid", "yes_ask")]
        except (KeyError, TypeError, ValueError):
            continue
        if 0 < bid <= ask < 1:
            book[t] = (bid, ask)
    # If the latest candle is invalid the older price cannot replace it.
    last = max((t for t in seen if t <= cut), default=None)
    if last not in book or cut - last > 120:
        return None
    bid, ask = book[last]
    return dict(
        age=cut - last,
        width=ask - bid,
        midpoint=(ask + bid) / 2,
        future=[
            [book[t][1], 1 - book[t][0]] if t in book else [None, None]
            for t in (cut + 60, cut + 180, cut + 300)
        ],
    )


def checkpoint(result, path):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, sort_keys=True, allow_nan=False) + "\n")
    tmp.replace(path)


def run():
    pin = json.loads((HERE / "selection.json").read_text())
    require(checksum(ROOT / "selected.json") == pin["strikes"], "different strikes")
    rows = json.loads((ROOT / "selected.json").read_text())
    cache = Cache(ROOT / "candles", delay=0.25)
    prices = []
    counts = Counter()
    for i, r in enumerate(rows, 1):
        t = r["cut"]
        data = cache.get(
            "/" + r["ticker"] + "/candlesticks", start_ts=t - 180, end_ts=t + 300, period_interval=1
        )
        pair = quotes(data, r["ticker"], t)
        if pair:
            prices.append(dict(r, **pair))
            counts["fresh"] += 1
            counts["tight"] += int(pair["width"] <= 0.01 + 1e-10)
        if i % 100 == 0 or i == len(rows) or i == 10:
            progress = dict(
                received=i, target=len(rows), at=datetime.now(UTC).isoformat(), **counts
            )
            checkpoint(progress, ROOT / "progress.json")
            print(progress, flush=True)
        if i % 500 == 0 or i == len(rows):
            checkpoint(dict(received=i, prices=prices), ROOT / "prices.json")
    require(len(cache.hashes) == len(rows), "duplicate contract")
    checkpoint(cache.hashes, ROOT / "hashes.json")


if __name__ == "__main__":
    run()
