"""Observe disagreement between minute candles and the first later public depth sample."""

import json
from collections import Counter

from research.arena.data import checksum, require
from research.frontier.archive import Fetch
from research.next.depth import ROOT as DEPTH
from research.next.depth import walk
from research.next.liquidity import load, observation

from .bars import ROOT, parse

PIN = "8cad2f0f854698cb5c3699fccef6819bfbe0f0167513e4802fd779586b60c469"


def public_bars(keys, tip):
    fetch = Fetch()
    fetch.folder = ROOT / "depth"
    fetch.folder.mkdir(exist_ok=True, parents=True)
    raw = fetch.get(
        "/candlesticks",
        market_tickers=",".join(sorted(keys)),
        start_ts=int(tip) - 4800,
        end_ts=int(tip),
        period_interval=1,
    )
    candles = {}
    for market in raw["markets"]:
        k = market["market_ticker"]
        require(k in keys and k not in candles, "unexpected response")
        bars = market["candlesticks"]
        candles[k] = {v["end_period_ts"]: parse(v)[0] for v in bars}
        require(len(candles[k]) == len(bars), "duplicate bar")
    require(set(candles) == set(keys), "coverage changed")
    return candles, fetch.hashes


def continuity(bars, ts, when, side, limit, origin):
    # Allow up to two minutes of age. The origin comes from the latest actual book.
    last = max((at for at in bars if ts < at <= when), default=None)
    if last is None:
        return when - origin <= 120
    quote = bars[last][side]
    return when - last <= 120 and 0 < quote <= limit + 1e-9


def crosscheck(tape, candles):
    counts = {m: Counter() for m in (1, 3, 5)}
    for ts in range(int(tape[0]["at"] // 60) * 60 + 60, int(tape[0]["tip"]), 60):
        origin = [v for v in tape if 0 <= ts - v["at"] <= 45]
        if not origin:
            continue
        snap = origin[-1]
        for ticker, book in snap["books"].items():
            if not all(book) or sum(side[0][0] for side in book) > 1.01 + 1e-10:
                continue
            for minute, c in counts.items():
                when = ts + 60 * minute
                if when + 45 >= snap["tip"]:
                    continue
                check = observation(tape, ticker, when)
                bar = candles[ticker].get(when)
                for side, ladder in enumerate(book):
                    limit = ladder[0][0]
                    if not walk(ladder, 1, limit)["full"]:
                        continue
                    c["opportunities"] += 1
                    if not check or check[1] is None:
                        c["no_depth"] += 1
                        continue
                    present = bar is not None and 0 < bar[side] < 1
                    passes = present and bar[side] <= limit + 1e-9
                    category = "absent" if not present else "eligible" if passes else "worse"
                    c[category] += 1
                    carry = continuity(candles[ticker], ts, when, side, limit, snap["source"])
                    visible = walk(check[1][side], 1, limit)["full"]
                    c["carry_eligible"] += int(carry)
                    c["visible"] += int(visible)
                    c["carry_missed"] += int(visible and not carry)
                    c["carry_false"] += int(carry and not visible)
                    c["exact_missed"] += int(visible and not passes)
                    c["exact_false"] += int(passes and not visible)
                    for size in (1, 10, 100):
                        if walk(check[1][side], size, limit)["full"]:
                            c[f"{category}_visible_{size}"] += 1
    return counts


def run():
    require(checksum(DEPTH / "tape.jsonl") == PIN, "depth tape drift")
    tape, _, _ = load()
    events = tape["0022600354"]
    keys = {k for v in events for k in v["keys"] if not k.startswith("KXNBAGAME-")}
    for v in events:
        v["books"] = {k: b for k, b in v["books"].items() if k in keys}
    candles, pins = public_bars(keys, events[0]["tip"])
    result = dict(
        tape=PIN,
        hashes=pins,
        keys=len(keys),
        snapshots=len(events),
        tests=crosscheck(events, candles),
    )
    print(result)
    (ROOT / "depth.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
