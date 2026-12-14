"""Select trades before evaluating their prices, leg forecasts or settlement."""

import json
from collections import Counter
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.linked.history import identities
from statseye.exchange import SERIES

from .source import HERE, ROOT, Cache, panel, stream, write


def validate(name):
    pin = json.loads((HERE / (name + ".json")).read_text())
    require(pin["plan"] == checksum(HERE / "plan.md"), "plan drift")
    return pin


def decode(r, m):
    require(r["ticker"] == m["ticker"] and m["market_type"] == "binary", "market mismatch")
    components = m["mve_selected_legs"]
    require(
        len(components) >= 2
        and len(set(v["market_ticker"] for v in components)) == len(components),
        "bad legs",
    )
    keys = []
    for v in components:
        key = v["market_ticker"]
        require(
            v["side"] in ("yes", "no") and key.startswith(v["event_ticker"] + "-"), "invalid leg"
        )
        keys.append([key, v["side"] == "yes"])
    at = datetime.fromisoformat(r["created_time"]).timestamp()
    price = float(r["yes_price_dollars"])
    size = float(r["count_fp"])
    require(
        datetime.fromisoformat(m["open_time"]).timestamp() <= at
        and size > 0
        and 0 <= price <= 1
        and abs(price + float(r["no_price_dollars"]) - 1) < 1e-8,
        "invalid trade",
    )
    side = r["taker_outcome_side"]
    require(side in ("yes", "no"), "invalid trade side")
    value = float(m["settlement_value_dollars"]) if m["status"] == "finalized" else None
    return dict(
        ticker=r["ticker"],
        id=r["trade_id"],
        at=at,
        yes=price,
        taker=side,
        size=size,
        legs=keys,
        paid=value,
    )


def candidates(rows, markets, lookup, t, counts, used):
    for r in sorted(rows, key=lambda x: (datetime.fromisoformat(x["created_time"]), x["trade_id"])):
        k = r["ticker"]
        if k not in markets:
            counts["single"] += 1
            continue
        m = markets[k]
        if r["is_block_trade"]:
            counts["block"] += 1
            continue
        if m.get("mve_collection_ticker") != "KXMVECROSSCATEGORY-R":
            counts["other_collection"] += 1
            continue
        keys = [v["market_ticker"] for v in m["mve_selected_legs"]]
        if not all(key.split("-")[0] in SERIES for key in keys):
            counts["other_legs"] += 1
            continue
        if not all(key in lookup for key in keys):
            counts["outside_W42"] += 1
            continue
        cuts = [lookup[key] for key in keys]
        if min(cuts) < t:
            counts["past_cut"] += 1
            continue
        same = max(cuts) == t
        # Separate first occurrences for same-start and broader samples.
        if (k, same) in used:
            counts["repeated"] += 1
            continue
        used.add((k, same))
        counts["same" if same else "other_start"] += 1
        yield dict(decode(r, m), cut=t, same=same)


def run():
    pin = validate("archive")
    require(pin["w42"] == checksum(HERE.parent / "bridge/players.json"), "W42 reference")
    d = panel()
    keys, players, _ = identities(build(True))
    np.testing.assert_array_equal(keys, d["tickers"])
    lookup = {
        key: int(d["cut"][i])
        for i, j in zip(*np.nonzero(keys != ""), strict=True)
        if (key := keys[i, j])
    }
    require(len(lookup) == 84855, "contracts")
    fetch = Cache()
    counts = Counter()
    sample = []
    delays = []
    seen = set()
    used = set()
    for t, rows, markets in stream(fetch, d["cut"]):
        require(not seen.intersection(r["trade_id"] for r in rows), "repeated trade")
        seen.update(r["trade_id"] for r in rows)
        delays.append(min(datetime.fromisoformat(r["created_time"]).timestamp() - t for r in rows))
        sample.extend(candidates(rows, markets, lookup, t, counts, used))
    require(
        fetch.hashes == pin["raw"] and sum(counts.values()) == len(seen) == pin["trades"],
        "archive drift",
    )
    path = ROOT / "sample.json"
    write(path, sample)
    np.save(ROOT / "players.npy", players)
    result = dict(
        plan=pin["plan"],
        archive=checksum(HERE / "archive.json"),
        counts=dict(counts),
        first_delay=np.quantile(delays, [0, 0.25, 0.5, 0.75, 1]).tolist(),
        file=checksum(path),
        players=checksum(ROOT / "players.npy"),
    )
    write(ROOT / "selection.json", result)
    print(result)


if __name__ == "__main__":
    run()
