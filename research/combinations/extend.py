"""W91. Point-in-time retrieval for later-start games in sampled combinations."""

import gzip
import hashlib
import json
from collections import defaultdict
from datetime import datetime

from research.arena.data import checksum, require
from research.flow.archive import matrix
from research.frontier.archive import ROOT as D1
from statseye.nba_feeds import ET

from .sample import validate
from .source import HERE, ROOT, Cache, panel, write


def eastern(t):
    return str(datetime.fromtimestamp(t, ET).date())


def selected(broad):
    pin = validate("selection")
    require(
        pin["archive"] == checksum(HERE / "archive.json")
        and pin["file"] == checksum(ROOT / "sample.json")
        and pin["players"] == checksum(ROOT / "players.npy"),
        "selection drift",
    )
    rows = json.loads((ROOT / "sample.json").read_text())
    d = panel()
    index = {key: (i, j) for i, row in enumerate(d["tickers"]) for j, key in enumerate(row) if key}
    out = {}
    off_date = 0
    for r in rows:
        t = r["cut"]
        if not broad and not r["same"]:
            continue
        if broad and any(
            eastern(d["cut"][index[k][0]] + 1800) != eastern(t + 1800) for k, _ in r["legs"]
        ):
            off_date += 1
            continue
        old = out.setdefault(r["ticker"], r)
        require(old["at"] <= r["at"], "decision order")
    return d, index, list(out.values()), off_date


def terms(keys):
    pin = json.loads((HERE.parent / "bridge/players.json").read_text())
    require(checksum(D1 / "archive.json") == pin["archive"], "D1 reference")
    out = {}
    for k, digest in json.loads((D1 / "archive.json").read_text())["raw"].items():
        raw = gzip.decompress((D1 / "raw" / (k + ".gz")).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == digest, "term drift")
        for m in json.loads(raw)["markets"]:
            key = m.get("ticker")
            if key in keys:
                require(key not in out and m["market_type"] == "binary", "duplicate market")
                opened = datetime.fromisoformat(m["open_time"]).timestamp()
                value = float(m["settlement_value_dollars"]) if m["status"] == "finalized" else None
                out[key] = (opened, value)
    require(out.keys() == keys, "missing terms")
    return out


def collect(fetch, d, index, rows, meta):
    need = defaultdict(set)
    for r in rows:
        t = r["cut"]
        for k, _ in r["legs"]:
            i, _ = index[k]
            require(d["cut"][i] >= t, "started game")
            if d["cut"][i] > t and meta[k][0] <= t:
                need[t].add(k)
    extra = {}
    for t, group in sorted(need.items()):
        ordered = sorted(group)
        for j in range(0, len(ordered), 90):
            keys = ordered[j : j + 90]
            data = fetch.read(
                "/candlesticks",
                market_tickers=",".join(keys),
                start_ts=t - 240,
                end_ts=t,
                period_interval=1,
            )["markets"]
            require(
                len(data) == len(keys) and {m["market_ticker"] for m in data} == set(keys),
                "missing candles",
            )
            for m in data:
                k = m["market_ticker"]
                require(
                    all(t - 240 <= bar["end_period_ts"] <= t for bar in m["candlesticks"]),
                    "bar timing",
                )
                extra[t, k] = matrix(m, k, t, meta[k][0], False)[59:64]
        if len(fetch.hashes) % 25 == 0:
            print(len(fetch.hashes), len(extra), flush=True)
    return extra


def run():
    d, index, rows, off = selected(True)
    meta = terms({k for r in rows for k, _ in r["legs"]})
    fetch = Cache()
    extra = collect(fetch, d, index, rows, meta)
    result = dict(
        n=len(rows),
        off_date=off,
        legs=len(meta),
        extra=len(extra),
        requests=len(fetch.hashes),
        selection=checksum(HERE / "selection.json"),
        protocol=checksum(HERE / "broad.md"),
    )
    write(ROOT / "extended.json", dict(result, raw=fetch.hashes))
    print(result)


if __name__ == "__main__":
    run()
