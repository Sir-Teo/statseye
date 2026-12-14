"""W146. Public candles around fixed initial limits, matched to separate receipts."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import Cache, write
from research.execution.bars import parse
from statseye.core import instant

from .books import HERE, ROOT


def records():
    pin = json.loads((HERE / "local.json").read_text())
    file = ROOT / "records.json"
    require(
        pin["file"] == checksum(file) and pin["plan"] == checksum(HERE / "plan.md"), "W145 drift"
    )
    return json.loads(file.read_text())


def inputs(rows):
    groups = defaultdict(set)
    for row in rows:
        tip = int(instant(row["deadline"]).timestamp()) + 60 * row["lead"]
        groups[tip].update(v["key"] for v in row["lines"])
    fetch = Cache()
    fetch.folder = ROOT / "raw"
    fetch.folder.mkdir(exist_ok=True)
    full = {}
    for tip, names in sorted(groups.items()):
        names = sorted(names)
        start, end = tip - 95 * 60, tip - 10 * 60
        for j in range(0, len(names), 55):
            keys = names[j : j + 55]
            result = fetch.read(
                "/candlesticks",
                market_tickers=",".join(keys),
                start_ts=start,
                end_ts=end,
                period_interval=1,
            )["markets"]
            require(
                len(result) == len(keys) and {r["market_ticker"] for r in result} == set(keys),
                "missing contract",
            )
            for market in result:
                k = market["market_ticker"]
                require(k not in full, "repeated contract")
                bars = {}
                for r in market["candlesticks"]:
                    t = r["end_period_ts"]
                    require(start <= t <= end and t % 60 == 0 and t not in bars, "bar timing")
                    (a, b), _, vol = parse(r)
                    require(not vol < 0, "invalid volume")
                    bars[t] = (a, b, np.nan, vol, 1)
                full[k] = bars
        print("markets", len(full), "requests", len(fetch.hashes), flush=True)
    return full, fetch.hashes


def panel(rows, full):
    data = []
    for row in rows:
        t = int(instant(row["deadline"]).timestamp())
        for q, y in zip(row["lines"], row["outcomes"], strict=True):
            key = q["key"]
            require(key == y["key"], "mismatched label")
            bars = np.full((10, 5), np.nan)
            bars[:, 4] = 0
            for j in range(-4, 6):
                if t + 60 * j in full[key]:
                    bars[j + 4] = full[key][t + 60 * j]
            data.append(
                dict(
                    ticker=key,
                    stat=q["stat"],
                    event=row["event"],
                    lead=row["lead"],
                    cut=t,
                    ask=q["ask"],
                    target=y["ask"] or [np.nan] * 2,
                    status=y["status"],
                    bars=bars,
                )
            )
    return {k: np.stack([v[k] for v in data]) for k in data[0]}


def carry(start, bars):
    """Only an absent bar allows carry. A one-sided refresh clears both quotes."""
    price = start.copy()
    for b in bars.transpose(1, 0, 2):
        price = np.where(b[:, 4:5] == 1, b[:, :2], price)
    return price


def agreement(a, b):
    return dict(
        both=int((a & b).sum()),
        only_bar=int((a & ~b).sum()),
        only_local=int((~a & b).sum()),
        neither=int((~a & ~b).sum()),
    )


def compare(d):
    out = {}
    end = d["bars"][:, -1]
    exact = end[:, :2]
    held = carry(d["ask"], d["bars"][:, 5:])
    for k, m in (
        ("all", np.ones(len(end), bool)),
        ("series", np.isin(d["status"], ["observed", "absent_ticker"])),
    ):
        r = {}
        local = d["target"] <= d["ask"] + 1e-9
        missing = m & (end[:, 4] == 0)
        for name, bar in (("exact", exact), ("carry", held)):
            r[name] = agreement((bar <= d["ask"] + 1e-9)[m], local[m])
        r.update(
            n=int(m.sum()),
            missing=int(missing.sum()),
            local_matches_without_bar=int(local[missing].sum()),
            local_matches=int(local[m].sum()),
        )
        out[k] = r
    return out


def run():
    rows = records()
    full, hashes = inputs(rows)
    d = panel(rows, full)
    path = ROOT / "panel.npz"
    np.savez_compressed(path, **d)
    result = compare(d)
    write(
        ROOT / "archive.json",
        dict(
            source=checksum(HERE / "local.json"),
            file=checksum(path),
            raw=hashes,
            tickers=len(full),
            results=result,
        ),
    )
    print(result)


if __name__ == "__main__":
    run()
