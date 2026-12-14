"""Match independent moneylines to home-winner books observed before a scan."""

import json
from collections import defaultdict

import numpy as np

from .depth import ROOT
from .liquidity import load, observation


def midpoint(book):
    if not book or not all(book):
        return None
    a, b = book[0][0][0], book[1][0][0]
    if a + b > 1.05 + 1e-9:
        return None
    return (a + 1 - b) / 2


def price_tests(tape, lines):
    groups = defaultdict(dict)
    for r in lines:
        if (
            r["market"] == "moneyline"
            and r["line"] == 0
            and 0 <= r["received"] - r["source"] <= 120
        ):
            groups[r["event"], r["received"]][r["book"]] = r["p"]
    pairs = []
    for (e, at), prices in sorted(groups.items()):
        if len(prices) < 3:
            continue
        snaps = tape.get(e, [])
        current = next(
            (s for s in reversed(snaps) if s["at"] <= at and 0 <= at - s["source"] <= 45), None
        )
        if not current:
            continue
        keys = [k for k in current["keys"] if k.startswith("KXNBAGAME-")]
        if len(keys) != 1:
            continue
        key = keys[0]
        p = midpoint(current["books"].get(key))
        later = observation(snaps, key, at + 300)
        target = midpoint(later[1]) if later else None
        if p is not None and target is not None:
            pairs.append((e, p, float(np.median(list(prices.values()))), target))
    scores = dict(scans=len(groups), paired=len(pairs), games=len({v[0] for v in pairs}))
    if pairs:
        p, q, y = np.array([v[1:] for v in pairs]).T
        scores["mse"] = {
            k: float(np.mean((v - y) ** 2))
            for k, v in dict(carry=p, consensus=q, average=(p + q) / 2).items()
        }
        scores["target_changes"] = int(sum(abs(p - y) > 1e-9))
    return scores


if __name__ == "__main__":
    tape, lines, _ = load()
    out = price_tests(tape, lines)
    (ROOT / "discovery.json").write_text(json.dumps(out, indent=2, allow_nan=False))
    print(out)
