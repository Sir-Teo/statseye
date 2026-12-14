"""W102. Acquire post-decision paths for every W86 question."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import Cache, write
from research.execution.bars import parse, path
from research.flow.features import mid, width
from research.linked.data import ROOT as W86
from research.linked.data import load

from .archive import HERE, ROOT

PIN = HERE.parent / "linked/history.json"


def inputs():
    file = W86 / "history10.npz"
    require(checksum(file) == json.loads(PIN.read_text())["results"]["30"]["file"], "W86 drift")
    with np.load(file) as f:
        return dict(f)


def batches(d, fetch):
    groups = defaultdict(list)
    require(len(set(d["ticker"])) == len(d["ticker"]), "duplicate ticker")
    for i, t in enumerate(d["cut"]):
        groups[int(t)].append(i)
    for t, ids in sorted(groups.items()):
        for j in range(0, len(ids), 80):
            selected = {d["ticker"][i]: i for i in ids[j : j + 80]}
            rows = fetch.read(
                "/candlesticks",
                market_tickers=",".join(selected),
                start_ts=t - 180,
                end_ts=t + 300,
                period_interval=1,
            )["markets"]
            require(
                len(rows) == len(selected) and {r["market_ticker"] for r in rows} == set(selected),
                "batch coverage",
            )
            for row in rows:
                yield selected[row["market_ticker"]], t, row["candlesticks"]


def extract(t, rows):
    times = [r["end_period_ts"] for r in rows]
    require(
        len(set(times)) == len(times)
        and all(t - 180 <= v <= t + 300 and (v - t) % 60 == 0 for v in times),
        "bar clock",
    )
    recent = [v for v in times if t - 120 <= v <= t]
    require(bool(recent), "absent price")
    price = np.array(parse(rows[times.index(max(recent))])[0])
    require(np.isfinite(price).all() and abs(width(price) - 0.01) < 1e-8, "invalid quote")
    future, worst, seen, volume = path(rows, t)
    return price, (t - max(recent)) // 60, future, worst, seen, volume


def run():
    d = inputs()
    fetch = Cache()
    fetch.folder = ROOT / "expanded"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    result = [None] * len(d["ticker"])
    for n, (i, t, rows) in enumerate(batches(d, fetch), 1):
        result[i] = extract(t, rows)
        if n % 2000 == 0:
            print(n, len(fetch.hashes), flush=True)
    ask, age, future, worst, seen, volume = map(np.array, zip(*result, strict=True))
    np.testing.assert_allclose(mid(ask), d["midpoint"], atol=1e-12, rtol=0)
    np.testing.assert_array_equal(age, d["age"])
    prior = load()
    lookup = {k: i for i, k in enumerate(d["ticker"])}
    a = prior["archive"]
    ids = np.array([lookup[k] for k in prior["ticker"][a]])
    for k, v in dict(cut=d["cut"], close=future, worst=worst, volume=volume, seen=seen).items():
        np.testing.assert_allclose(prior[k][a], v[ids], atol=1e-12, rtol=0)
    outside = np.ones(len(ask), bool)
    outside[ids] = False
    out = ROOT / "expanded.npz"
    np.savez_compressed(
        out,
        ticker=d["ticker"],
        ask=ask,
        future=future,
        worst=worst,
        volume=volume,
        seen=seen,
        outside=outside,
    )
    report = dict(
        n=len(ask),
        games=len(set(d["event"])),
        outside=int(outside.sum()),
        reconciled=len(ids),
        requests=len(fetch.hashes),
        file=checksum(out),
        plan=checksum(HERE / "expansion.md"),
        history=checksum(PIN),
        prior=checksum(HERE.parent / "linked/panel.json"),
    )
    write(ROOT / "expanded.json", dict(report, raw=fetch.hashes))
    print(report)


if __name__ == "__main__":
    run()
