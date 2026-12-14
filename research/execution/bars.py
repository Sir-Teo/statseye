"""Reconstruct the full minute path of each preselected W3 executable contract."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from research.arena.data import require
from research.prior.archive import ROOT as OLD
from research.prior.archive import Cache
from research.tight.fetch import ROOT as NEW

ROOT = Path(".data/execution")
HERE = Path(__file__).parent


def number(row, key):
    if not row:
        return np.nan
    try:
        return float(row.get(key + "_dollars", row.get(key)))
    except (ValueError, TypeError):
        return np.nan


def parse(bar):
    bid, ask = bar.get("yes_bid"), bar.get("yes_ask")
    b, a = number(bid, "close"), number(ask, "close")
    close = [a, 1 - b] if 0 < b <= a < 1 else [np.nan] * 2
    high = [number(ask, "high"), 1 - number(bid, "low")]
    # A price of one or zero can reflect a missing side, never an admissible order.
    worst = [p if 0 < p < 1 and p >= c - 1e-9 else np.nan for p, c in zip(high, close, strict=True)]
    volume = bar.get("volume_fp", bar.get("volume"))
    return close, worst, float(volume) if volume is not None else np.nan


def path(rows, cut):
    close = np.full((5, 2), np.nan)
    worst = close.copy()
    seen = np.zeros(5, bool)
    volume = np.full(5, np.nan)
    for row in rows:
        t = row["end_period_ts"] - cut
        if not 0 < t <= 300:
            continue
        require(t % 60 == 0, "off grid")
        j = int(t // 60) - 1
        require(not seen[j], "duplicate minute")
        seen[j] = True
        close[j], worst[j], volume[j] = parse(row)
    return close, worst, seen, volume


def older(d):
    pins = json.loads((OLD / "hashes.json").read_text())
    cache = Cache(OLD / "candles")
    for k, t in zip(d["ticker"], d["cut"], strict=True):
        r = cache.get(
            "/" + k + "/candlesticks", start_ts=int(t) - 180, end_ts=int(t) + 300, period_interval=1
        )
        require(r["ticker"] == k, "wrong archived contract")
        yield path(r["candlesticks"], t)
    require(all(pins[k] == v for k, v in cache.hashes.items()), "different historical minutes")


def recent(d):
    batches = [
        (NEW / "raw", key, h) for _, key, h, *_ in json.loads((NEW / "archive.json").read_text())
    ]
    extra = json.loads(Path("research/edge/selection.json").read_text())["hashes"]
    batches.extend((NEW.parent / "edge/extra", key, h) for key, h in extra.items())
    wanted = dict(zip(d["ticker"], d["cut"], strict=True))
    result = {}
    for folder, key, pin in batches:
        raw = gzip.decompress((folder / (key + ".gz")).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == pin, "different recent minutes")
        for market in json.loads(raw)["markets"]:
            key = market["market_ticker"]
            if key in wanted:
                require(key not in result, "duplicate contract")
                result[key] = path(market["candlesticks"], wanted[key])
    require(set(result) == set(wanted), "missing contract")
    for k in d["ticker"]:
        yield result[k]


def paths(a, b):
    for panel, reader in ((a, older), (b, recent)):
        full = tuple(np.stack(v) for v in zip(*reader(panel), strict=True))
        require(
            np.allclose(full[0][:, [0, 2, 4]], panel["future"], equal_nan=True, rtol=0, atol=1e-12),
            "not the original execution sample",
        )
        panel.update(close=full[0], worst=full[1], seen=full[2], volume=full[3])
    return {k: np.concatenate((a[k], b[k])) for k in a}
