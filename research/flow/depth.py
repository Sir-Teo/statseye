"""Chronological diagnostics for visible quantity at both best prices."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee
from research.execution.depth_check import PIN
from research.next.depth import ROOT as DEPTH
from research.next.liquidity import load, observation

from .archive import HERE, ROOT


def mark(book):
    if not book or not all(book):
        return None
    ask, opposite = book[0][0][0], book[1][0][0]
    return (ask + 1 - opposite) / 2


def signal(book):
    q = mark(book)
    if q is None:
        return None
    (ask, ask_size), (no, bid_size) = book[0][0], book[1][0]
    width = ask + no - 1
    if width > 0.0100000001 or min(ask_size, bid_size) < 1:
        return None
    imbalance = (bid_size - ask_size) / (bid_size + ask_size)
    return q, imbalance * width / 2, ask, no


def metrics(rows, forward=False):
    if not rows:
        return dict(n=0)
    q, shift, ask, no, y = np.asarray(rows).T
    move = y - q
    active = np.abs(shift) > 1e-10
    changed = active & (np.abs(move) > 1e-10)
    cost = np.where(shift > 0, ask, no)
    marked = np.where(shift > 0, y, 1 - y) - cost - fee(cost)
    weights = {"carry": 0, "half": 0.5, "weighted": 1}
    if forward:
        weights["tenth"] = 0.1
    return dict(
        abs_move=float(np.mean(np.abs(move))),
        n=len(rows),
        changed=int(changed.sum()),
        active=int(active.sum()),
        accuracy=float(np.mean(np.sign(move[changed]) == np.sign(shift[changed])))
        if changed.any()
        else None,
        mse={k: np.mean((move - c * shift) ** 2) for k, c in weights.items()},
        directional_move=float(np.mean((move * np.sign(shift))[active])) if active.any() else None,
        net_mark=float(np.mean(marked[active])) if active.any() else None,
    )


def grade(events, forward=False):
    result = {}
    for delay in (60, 180, 300):
        groups = defaultdict(list)
        count = 0
        used = set()
        for event, tape in sorted(events.items()):
            for v in tape:
                origin = v["issued"] if forward else v["at"]
                if origin is None:
                    continue
                when = origin + delay
                if when + 45 >= v["tip"]:
                    continue
                for k, book in v["books"].items():
                    if k.startswith("KXNBAGAME-"):
                        continue
                    s = signal(book)
                    if s is None:
                        continue
                    count += 1
                    bucket = (event, k, int(origin // 300))
                    first = bucket not in used
                    used.add(bucket)
                    rec = observation(tape, k, when)
                    later = mark(rec[1]) if rec else None
                    if later is None:
                        continue
                    row = (*s, later)
                    groups["all"].append(row)
                    groups["game/" + event].append(row)
                    if first:
                        groups["first"].append(row)
        result[str(delay)] = dict(
            eligible=count,
            missing=count - len(groups["all"]),
            first_eligible=len(used),
            stats={k: metrics(v, forward) for k, v in sorted(groups.items())},
        )
    return result


def run():
    require(checksum(DEPTH / "tape.jsonl") == PIN, "different tape")
    events, _, _ = load()
    data = dict(
        tape=PIN, design=checksum(HERE / "models.md"), games=len(events), report=grade(events)
    )
    (ROOT / "depth.json").write_text(
        json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    for delay, v in data["report"].items():
        print(delay, v["stats"]["all"])


if __name__ == "__main__":
    run()
