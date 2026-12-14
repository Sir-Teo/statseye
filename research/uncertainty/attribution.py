"""W61. Isolate incremental returns and follow the exact selected contracts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee
from research.flow.features import mid, quotes
from research.margins.market import DECISION, archive
from research.margins.model import compare

from .archive import WINDOW
from .execution import LAGS, paths, scales
from .market import books, invert, over
from .replay import HERE, ROOT, save


def mark(path, mask, initial, later):
    active, route, side, limit, value, _, _ = path
    i = np.arange(len(active))

    def chosen(price):
        raw = mid(price[i, route])
        return np.where(side == 0, raw, 1 - raw)

    start, end = chosen(initial), chosen(later)
    ok = mask & np.isfinite(end)
    require(np.all(active[mask]) and np.isfinite(start[mask]).all(), "invalid entry")
    cost = limit + fee(limit)
    return dict(
        matched=int(mask.sum()),
        marked=int(ok.sum()),
        movement_cents=round(float(100 * (end - start)[ok].sum()), 6),
        mark_cents=round(float(100 * (end - cost)[ok].sum()), 6),
        settled_cents=int(value[ok].sum()),
    )


def attribute(days, paths_by_model, price, later, lag):
    full = paths_by_model["full"]
    act, route, side, _, value, matched, vol = full
    result = np.where(matched[lag], value, 0)
    controls = {}
    for name, path in paths_by_model.items():
        if name == "full":
            continue
        on, r, s, _, v, m, _ = path
        base = np.where(m[lag], v, 0)
        same = on & act & (route == r) & (side == s)
        require(np.array_equal(base[same], result[same]), "matched order drift")
        controls[name] = dict(
            signals=int(on.sum()),
            matches=int(m[lag].sum()),
            net_cents=int(base.sum()),
            shared_signals=int(same.sum()),
            shared_matches=int((same & matched[lag]).sum()),
            shared_net_cents=int(result[same].sum()),
            different_full_cents=int(result[~same].sum()),
            different_control_cents=int(base[~same].sum()),
            paired=compare(days, base, result, 12),
        )
    return dict(
        net_cents=int(result.sum()),
        mark=mark(full, matched[lag], price, later),
        volume=mark(full, vol[lag], price, later),
        controls=controls,
    )


def run():
    raw, law, _, n = archive()
    d = {k: v[:n] for k, v in raw.items()}
    sizes = scales(d, law)
    with np.load(ROOT / "nba.npz") as f:
        i = f["year"] == 2027
        require(np.array_equal(f["event"][i], d["event"]), "out of order")
        recent = law.scale * f["recent"][i] / f["expanding"][i]
    # A matched mark is diagnostic only. No data later than the input
    # snapshot is passed to the decision function.
    later = quotes(d["spread"][:, :, DECISION + 23 : DECISION + 26])[0][:, :, -1]
    short = dict(d, spread=d["spread"][:, :, WINDOW])
    reference = json.loads((HERE / "stress.json").read_text())["results"]
    results = {}
    for delay in (0, 1):
        w, price, _ = books(d, delay)
        path = {
            k: paths(short, price, over(invert(law, w, size), d["level"]))
            for k, size in dict(full=sizes, anchor=law.scale, recent=recent).items()
        }
        tests = {}
        for lag in LAGS:
            item = attribute(d["date"], path, price, later, lag)
            target = reference[str(delay)]["pnl"]["delays"][str(lag)]["observed"]
            require(
                item["net_cents"] == target["net_cents"] and item["mark"]["matched"] == target["n"],
                "W59 drift",
            )
            print(
                delay,
                lag,
                item["mark"],
                item["volume"],
                [
                    (k, c["net_cents"], c["shared_matches"], c["paired"]["interval"])
                    for k, c in item["controls"].items()
                ],
            )
            tests[str(lag)] = item
        results[str(delay)] = tests
    save("attribution", dict(results=results, protocol=checksum(HERE / "attribution.md")))


if __name__ == "__main__":
    run()
