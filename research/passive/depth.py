"""Compare five-minute volume with public size already at the chosen bid."""

import argparse
import json
import time
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.execution.depth_check import PIN
from research.execution.live import read
from research.flow.live import FOLDER, UNTIL, inverse
from research.flow.live import HERE as W7
from research.next.depth import ROOT as DEPTH
from research.next.liquidity import load
from statseye.core import canonical, digest

from .archive import HERE, ROOT, Cache, save, trades
from .evaluate import DELAYS, QUEUES, execution, inputs, matched, volume
from .exit import models, report
from .patience import close
from .tape import CONTRACT, DOLLAR, decode

DEEP = {"10k": 10_000, "100k": 100_000}


def sample(book, tape, at):
    if not book or not all(book):
        return []
    width = sum(v[0][0] for v in book) - 1
    if width <= 1e-9 or width > 0.01 + 1e-9:
        return []
    rows = []
    for side in (0, 1):
        opposite, display = book[1 - side][0]
        limit = round((1 - opposite) * DOLLAR)
        require(
            display > 0 and abs(display * CONTRACT - round(display * CONTRACT)) < 1e-5,
            "invalid display",
        )
        same, through = volume(tape, side, limit, at, at + 300)
        result = {k: bool(matched(same, through, v)) for k, v in {**QUEUES, **DEEP}.items()}
        result["display"] = bool(max(0, same - round(display * CONTRACT)) + through >= CONTRACT)
        rows.append((display, result))
    return rows


def stats(rows):
    if not rows:
        return dict(n=0)
    display = np.array([a for a, _ in rows])
    return dict(
        n=len(rows),
        bid_size=np.quantile(display, [0, 0.1, 0.5, 0.9, 1]).tolist(),
        at_most={str(k): int((display <= k).sum()) for k in (100, 1000, 10000, 100000)},
        matches={k: sum(int(a[k]) for _, a in rows) for k in rows[0][1]},
    )


def prospective(folder):
    candidates = defaultdict(list)
    seen = set()
    for path in sorted(folder.glob("*.attempt")):
        spec = json.loads(path.read_text())
        require(
            digest(canonical(spec)) == path.stem and spec["plan"] == checksum(W7 / "forward.md"),
            "unverified attempt",
        )
        key = spec["keys"][0]
        if not key.startswith("KXNBAGAME-"):
            continue
        require(spec["keys"][1] == inverse(key), "wrong contract")
        pair = (spec["event"], spec["target"])
        require(pair not in seen, "duplicate attempt")
        seen.add(pair)
        state, books, lag = read(spec, folder)
        if state == "observed":
            candidates[key, int(spec["tip"])].append((spec["target"] + lag, books.get(key)))
    return candidates


def previous():
    require(checksum(DEPTH / "tape.jsonl") == PIN, "snapshot digest")
    snapshots, _, _ = load()
    candidates = defaultdict(list)
    for row in snapshots["0022600354"]:
        key = "KXNBAGAME-26DEC13NOPSAC-SAC"
        candidates[key, int(row["tip"])].append((row["at"], row["books"].get(key)))
    return candidates


def stress():
    d = inputs()
    windows = {}
    for j in range(6, 25):
        windows[j, 25 - j] = execution(d, j, duration=(25 - j) * 60, additional=DEEP)
    result = {}
    for delay in DELAYS:
        entry = execution(d, delay, additional=DEEP)
        result[str(delay)] = {}
        for queue in DEEP:
            exit_ = close(delay + 5, "rest", queue, windows)
            c, _ = models(d, entry, exit_, queue)
            z, _ = models(d, entry, exit_, queue, 0)
            result[str(delay)][queue] = dict(main=report(c, d["news"]), free=report(z, d["news"]))
    return result


def run(forward=False):
    require(not forward or time.time() >= UNTIL.timestamp(), "paired recorder still live")
    data = prospective(FOLDER) if forward else previous()
    cache = Cache(download=forward)
    boundary = json.loads((ROOT / "archive.json").read_text())["boundary"]
    rows = []
    events = {}
    for (k, tip), books in sorted(data.items()):
        cut = tip - 1800
        tape, _ = decode(trades(cache, k, cut, boundary), k, cut)
        require(len(tape) > 0, "missing trades")
        local = []
        for ts, book in books:
            if 0 <= ts - cut <= 1200:
                local.extend(sample(book, tape, ts - cut))
        rows.extend(local)
        require(k not in events, "tip changed")
        events[k] = stats(local)
    require(len(rows) > 0, "no paired observations")
    result = dict(
        plan=checksum(HERE / "depth.md"), events=events, pooled=stats(rows), trades=cache.hashes
    )
    if not forward:
        result.update(snapshot=PIN, stress=stress())
    save("forward" if forward else "depth", result)
    print(result["pooled"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--forward", action="store_true")
    run(parser.parse_args().forward)
