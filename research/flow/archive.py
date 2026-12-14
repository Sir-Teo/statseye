"""Build a synchronized pair of one-minute histories using W6 event identities."""

import gzip
import hashlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.execution.bars import number, parse
from research.winners.archive import ROOT as W6
from research.winners.archive import Cache, Fetch

HERE = Path(__file__).parent
ROOT = Path(".data/flow")
OFFSETS = np.arange(-63, 26)
YES, NO, MEAN, VOL, SEEN = range(5)


def inverse(key):
    event, who = key.rsplit("-", 1)
    require(
        key.startswith("KXNBAGAME-") and event.endswith(who) and len(who) == 3,
        "unexpected home contract",
    )
    other = event[-6:-3]
    require(other != who, "same team")
    return event + "-" + other


def metadata():
    manifest = json.loads((W6 / "sources.json").read_text())
    rows = {}
    for key, folder in (("meta", "meta"), ("current", "latest")):
        for digest, expected in manifest[key].items():
            src = gzip.decompress((W6 / folder / (digest + ".gz")).read_bytes())
            require(hashlib.sha256(src).hexdigest() == expected, "input drift")
            for row in json.loads(src)["markets"]:
                if "event_ticker" in row:
                    k = row["ticker"]
                    require(k not in rows, "duplicate market")
                    rows[k] = row
    return rows


def pair(k, records, payout):
    away = inverse(k)
    a, b = records[k], records[away]
    require(
        a["event_ticker"] == b["event_ticker"] == k.rsplit("-", 1)[0]
        and b["market_type"] == "binary",
        "mismatched markets",
    )
    require(
        b["status"] == "finalized" and float(b["settlement_value_dollars"]) == 1 - payout,
        "settlement mismatch",
    )
    return away, datetime.fromisoformat(b["open_time"]).timestamp()


def matrix(market, k, t, opened, reverse):
    data = np.full((len(OFFSETS), 5), np.nan)
    data[:, SEEN] = 0
    require(market.get("ticker", market.get("market_ticker")) == k, "different market")
    for bar in market["candlesticks"]:
        ts = bar["end_period_ts"]
        ix = (ts - t) // 60 - int(OFFSETS[0])
        require(
            (ts - t) % 60 == 0 and 0 <= ix < len(data) and not data[ix, SEEN],
            "duplicate or off-grid",
        )
        if ts < opened:
            continue
        (yes, no), _, vol = parse(bar)
        traded = number(bar.get("price"), "mean")
        if reverse:
            yes, no, traded = no, yes, 1 - traded
        require(not (vol < 0) and (not np.isfinite(traded) or 0 <= traded <= 1), "invalid trade")
        data[ix] = yes, no, traded, vol, 1
    return data


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    pin = json.loads((HERE.parent / "winners/archive.json").read_text())
    require(
        checksum(W6 / "quotes.npz") == pin["quotes"]
        and checksum(W6 / "sources.json") == pin["inputs"],
        "W6 drift",
    )
    q = dict(np.load(W6 / "quotes.npz"))
    meta = metadata()
    keys, opened = zip(
        *(pair(k, meta, y) for k, y in zip(q["ticker"], q["paid"], strict=True)), strict=True
    )
    arrays = np.empty((len(keys), 2, len(OFFSETS), 5))
    pins = json.loads((W6 / "sources.json").read_text())
    for side, folder in enumerate((W6, ROOT)):
        k = np.array(keys) if side else q["ticker"]
        start = opened if side else q["opened"]
        cache = Cache(folder / "bars", delay=0.25)
        recent = Fetch()
        recent.folder = folder / "latest"
        recent.folder.mkdir(exist_ok=True)
        for i in np.flatnonzero(q["year"] == 2026):
            t = int(q["cut"][i])
            one = cache.get(
                "/" + k[i] + "/candlesticks", start_ts=t - 3780, end_ts=t + 1500, period_interval=1
            )
            arrays[i, side] = matrix(one, k[i], t, start[i], side)
            if i % 200 == 0:
                print(side, i, flush=True)
        for v in np.unique(q["cut"][q["year"] == 2027]):
            t = int(v)
            ix = np.flatnonzero(q["cut"] == v)
            batch = recent.get(
                "/candlesticks",
                market_tickers=",".join(sorted(k[ix])),
                start_ts=t - 3780,
                end_ts=t + 1500,
                period_interval=1,
            )
            lookup = {r["market_ticker"]: r for r in batch["markets"]}
            require(
                len(lookup) == len(batch["markets"]) and set(lookup) == set(k[ix]), "wrong quotes"
            )
            for i in ix:
                arrays[i, side] = matrix(lookup[k[i]], k[i], t, start[i], side)
        if not side:
            require(
                cache.hashes == pins["history"]
                and all(pins["current"][a] == b for a, b in recent.hashes.items()),
                "wrong home bars",
            )
    require(
        np.allclose(arrays[:, 0, 64:69, :2], q["prices"], equal_nan=True, rtol=0, atol=1e-12),
        "W6 prices",
    )
    manifest = ROOT / "sources.json"
    manifest.write_text(json.dumps(dict(old=cache.hashes, current=recent.hashes), sort_keys=True))
    np.savez(ROOT / "pair.npz", bars=arrays, away=keys, **q)
    result = dict(
        plan=checksum(HERE / "plan.md"),
        home=pin["inputs"],
        away=checksum(manifest),
        pairs=len(keys),
        panel=checksum(ROOT / "pair.npz"),
    )
    (ROOT / "archive.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result)


if __name__ == "__main__":
    run()
