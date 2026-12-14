"""Features are constructed from only candles ending at or before the decision."""

import gzip
import hashlib
import json
import math
from collections import defaultdict

import numpy as np
from scipy.special import ndtr, ndtri

from research.arena.data import checksum, require
from research.frontier.archive import quote

from .fetch import D1, ROOT, batches, previous


def midpoint(pair):
    return (pair[0] + pair[1]) / 2 if pair else np.nan


def tick(row):
    try:
        b, a = [float(row[k]["close_dollars"]) for k in ("yes_bid", "yes_ask")]
        if 0 < b <= a < 1:
            return (b + a) * 0.5
    except (ValueError, TypeError, KeyError):
        pass
    return None


def motion(bars, cut, q):
    past = [r for r in bars if r["end_period_ts"] <= cut]
    opening = quote(past, cut - 3600)
    old = quote(past, cut - 600)
    current = sorted(
        [r for r in past if cut - 600 < r["end_period_ts"]], key=lambda r: r["end_period_ts"]
    )
    mids = [v for r in current if (v := tick(r)) is not None]
    require(len(mids) > 0, "empty current window")
    activity = sum(float(r.get("volume_fp") or 0) for r in current)
    interest = float(current[-1].get("open_interest_fp") or 0)

    def delta(pair):
        return (q - midpoint(pair)) if pair else 0.0

    return [
        delta(opening),
        delta(old),
        q - np.mean(mids),
        max(mids) - min(mids),
        len(mids) / 10,
        math.log1p(activity) / 10,
        math.log1p(interest) / 10,
        float(bool(opening)),
    ]


def rebuild(d):
    by_key = {k: i for i, k in enumerate(d["ticker"])}
    n = len(by_key)
    prior = np.full(n, np.nan)
    after = np.full((n, 3), np.nan)
    current = np.full((n, 8), np.nan)
    seen = set()
    records = json.loads((ROOT / "archive.json").read_text())
    for (cut, key, sha, n_requested, n_actual), (expected, requested) in zip(
        records, batches(d), strict=True
    ):
        require(cut == expected and len(requested) == n_requested, "window changed")
        raw = gzip.decompress((ROOT / "raw" / (key + ".gz")).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == sha, "candle hash")
        markets = json.loads(raw)["markets"]
        require(len(markets) == n_actual, "market count")
        for r in markets:
            ticker = r["market_ticker"]
            require(ticker not in seen and ticker in requested, "wrong contracts")
            seen.add(ticker)
            i = by_key[ticker]
            bars = r["candlesticks"]
            pair = quote(bars, cut)
            require(
                pair
                and abs(midpoint(pair) - d["midpoint"][i]) < 1e-10
                and abs(pair[1] - pair[0] - d["width"][i]) < 1e-10
                and pair[2] == d["age"][i],
                "T-30 drift",
            )
            current[i] = motion(bars, cut, d["midpoint"][i])
            prior[i] = midpoint(quote(bars, cut - 3600))
            later = quote(bars, cut + 1500)
            if later:
                after[i] = [midpoint(later), later[1] - later[0], later[2]]
    require(len(seen) == n and np.isfinite(current).all(), "missing D1 rows")
    return current, prior, after


def ladder(d):
    # Build ladder features before consulting participation or results. No
    # eligibility decision on another line can leak the player's future status.
    meta = D1 / "archive.json"
    require(
        checksum(D1 / "quotes.json") == json.loads(meta.read_text())["quotes"], "changed ladders"
    )
    books = defaultdict(list)
    for event, pid, stat, k, _ticker, cut, bid, ask, age in json.loads(
        (D1 / "quotes.json").read_text()
    ):
        if ask - bid <= 0.05 + 1e-12 and age <= 120:
            books[event, pid, stat, cut].append((k - 0.5, (bid + ask) / 2))
    # Approximate locations on each market's count scale. The regression can
    # shrink these noisy implied-location differences toward zero.
    scale = dict(pts=7.0, pra=9.0, reb=3.0, ast=2.5, fg3m=1.5)
    loc = {}
    for key, points in books.items():
        plausible = [x + scale[key[2]] * ndtri(q) for x, q in points if 0.08 < q < 0.92]
        if plausible:
            loc[key] = float(np.median(plausible))
    out = []
    for event, pid, stat, k, cut, q in zip(
        *(d[key] for key in ("event", "pid", "stat", "threshold", "cut", "midpoint")), strict=True
    ):
        points = books.get((event, pid, stat, cut), [])
        threshold = k - 0.5
        below = max(((x, p) for x, p in points if x < threshold), default=None)
        above = min(((x, p) for x, p in points if x > threshold), default=None)
        if below and above:
            x, p = below
            y, r = above
            a = (threshold - x) / (y - x)
            gap = ndtr((1 - a) * ndtri(p) + a * ndtri(r)) - q
        else:
            gap = 0.0
        total = [loc.get((event, pid, s, cut)) for s in ("pts", "reb", "ast", "pra")]
        full = None not in total and stat != "fg3m"
        mixed = (sum(total[:3]) - total[3]) * (1 if stat == "pra" else -1) / 10 if full else 0.0
        out.append([gap, float(bool(below and above)), mixed, float(full)])
    return np.asarray(out)


if __name__ == "__main__":
    sample = previous()
    current, early, late = rebuild(sample)
    np.savez(ROOT / "history.npz", ticker=sample["ticker"], motion=current, ladder=ladder(sample))
    # Separate the evaluation-only price file from all training features.
    np.savez(
        ROOT / "later.npz",
        ticker=sample["ticker"],
        early=early,
        late=late[:, 0],
        width=late[:, 1],
        age=late[:, 2],
    )
    print(len(current), np.isfinite(early).sum(), np.isfinite(late[:, 0]).sum())
