"""Build an as-of sample of components, retaining signals with missing siblings."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.extend import collect, eastern, selected
from research.combinations.grade import history
from research.combinations.receipt import books
from research.combinations.source import Cache, write
from research.execution.bars import path
from research.flow.archive import matrix
from research.flow.features import mid, quotes, width
from research.linked.data import subset
from research.linked.movement import interact
from statseye.exchange import SERIES

from .archive import HERE, PREV, ROOT, paths
from .payout import original, setup


def pressure(trades, prior):
    seen = set()
    grouped = defaultdict(list)
    for r in trades:
        t = r["cut"]
        key = r["id"]
        require(
            key not in seen and t < r["at"] <= t + 60 and r["taker"] in ("yes", "no"),
            "invalid transaction",
        )
        seen.add(key)
        gap = r["yes"] - prior[key]["information"] if key in prior else np.nan
        for k, side in r["legs"]:
            direction = 1 if (r["taker"] == "yes") == side else -1
            grouped[t, k].append(
                [
                    direction,
                    direction * np.log1p(r["size"]),
                    direction * r["yes"],
                    (1 if side else -1) * gap,
                ]
            )
    return grouped


def reference(terms, trades, split, spec, bars):
    d, index, main, _ = selected(True)
    require(
        [v["id"] for v in main] == [r["id"] for r in trades if r["cut"] < split], "source mismatch"
    )
    fetch = Cache()
    extra = collect(fetch, d, index, main, terms)
    require(fetch.hashes == json.loads((PREV / "extended.json").read_text())["raw"], "input drift")
    prior = history(d, index, main, terms, extra)
    later = books(spec, bars, {})
    for lag, name in enumerate(("current", "delayed")):
        for (t, k), v in later[name].items():
            prior[t, k, lag] = v
    return prior


def run():
    pin = json.loads((HERE / "archive.json").read_text())
    require(
        pin["plan"] == checksum(HERE / "plan.md")
        and pin["w91"] == checksum(PREV / "selection.json")
        and pin["w95"] == checksum(PREV / "later.json"),
        "archive drift",
    )
    trades, tips, terms, split, spec, bars = setup()
    ref = reference(terms, trades, split, spec, bars)
    groups = pressure(trades, original())
    fetch = Cache()
    fetch.folder = ROOT / "raw"
    records = []
    checked = 0
    for t, k, m in paths(fetch, trades):
        opened, paid, settled, updated = terms[k]
        ready = max(tips[k] + 43200, settled, updated)
        require(t + 420 < tips[k] and t + 120 < ready, "clock error")
        raw = matrix(m, k, t, opened, False)[58:71]
        future, worst, seen, volume = path(m["candlesticks"], t + 120)
        np.testing.assert_array_equal(future, raw[8:, :2])
        np.testing.assert_array_equal(seen, raw[8:, 4].astype(bool))
        arr = np.array(groups[t, k])
        has = np.isfinite(arr[:, 3])
        records.append(
            dict(
                cut=t + 120,
                ready=ready,
                date=eastern(t),
                ticker=k,
                stat=SERIES[k.split("-")[0]],
                later=t >= split,
                paid=paid,
                bars=raw[:8],
                future=future,
                worst=worst,
                volume=volume,
                signals=arr[:, :3].mean(0),
                gap=arr[has, 3].mean() if has.any() else 0.0,
                count=len(arr),
                scored=int(has.sum()),
            )
        )
    require(fetch.hashes == pin["raw"] and len(records) == pin["n"] == len(groups), "bad histories")
    d = {k: np.array([r[k] for r in records]) for k in records[0]}
    initial, _ = quotes(d["bars"][:, None])
    for lag in (0, 1):
        values = initial[:, 0, 5 - lag]
        for i, k in enumerate(d["ticker"]):
            original_price = ref.get((d["cut"][i] - 120, k, lag))
            if not original_price:
                require(not np.isfinite(values[i]).all(), "quote appeared")
            else:
                require(
                    abs(mid(values[i]) - original_price["prob"]) < 1e-10
                    and abs(width(values[i]) - original_price["width"]) < 1e-10,
                    "price changed",
                )
                checked += 1
    output = ROOT / "panel.npz"
    np.savez_compressed(output, **d)
    report = dict(
        file=checksum(output),
        n=len(records),
        confirmed=checked,
        archive=checksum(HERE / "archive.json"),
        contracts=len(set(d["ticker"])),
        later=int(d["later"].sum()),
        with_residual=int((d["scored"] > 0).sum()),
        transactions=len(trades),
        fractional=int(((d["paid"] > 0) & (d["paid"] < 1)).sum()),
        late=int((d["ready"] > np.array([tips[v] for v in d["ticker"]]) + 43200).sum()),
    )
    write(ROOT / "panel.json", report)
    print(report)


def load():
    pin = json.loads((HERE / "panel.json").read_text())
    require(
        checksum(ROOT / "panel.npz") == pin["file"]
        and checksum(HERE / "archive.json") == pin["archive"],
        "panel drift",
    )
    with np.load(ROOT / "panel.npz") as data:
        return dict(data)


def features(d, lag):
    require(lag in (0, 1), "invalid lag")
    past = d["bars"] if lag == 0 else d["bars"][:, :-1]
    book, age = quotes(past[:, None])
    now = book[:, 0, -1]
    i = np.flatnonzero(np.isfinite(now).all(1))
    q = subset(d, i)
    p = mid(now[i])
    w = width(now[i])
    q.update(ask=now[i], midpoint=p, width=w, tight=w <= 0.01000001)
    z = 0.5 - p
    s = q["stat"]
    base = interact(
        s,
        z,
        z**3,
        z * age[i, 0, -1],
        np.nan_to_num(p - mid(book[i, 0, -2])),
        np.nan_to_num(p - mid(book[i, 0, -4])),
        w * z,
    )
    flow = np.column_stack((base, interact(s, *q["signals"].T)))
    linked = np.column_stack((flow, interact(s, q["gap"])))
    return q, dict(control=base, flow=flow, linked=linked)


if __name__ == "__main__":
    run()
