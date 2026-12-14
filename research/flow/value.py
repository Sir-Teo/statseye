"""Value of predicting a future mark on the first signal per game."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import UNITS
from research.edge.execution import fee

from .archive import HERE, ROOT
from .features import sample
from .score import route


def first(d, p, unit):
    chosen, asks, future = route(d["offers"], d["delayed"])
    edge = np.column_stack((p, 1 - p)) - asks - fee(asks, unit=unit)
    signals = np.flatnonzero(edge.max(axis=1) >= 0.01 - 1e-10)
    signals = signals[np.argsort(d["time"][signals], kind="stable")]
    _, i = np.unique(d["game"][signals], return_index=True)
    ix = signals[i]
    side = edge[ix].argmax(axis=1)
    contract = chosen[ix, side]
    return dict(
        ix=ix,
        side=side,
        limit=asks[ix, side],
        entry=future[ix, :, side],
        bid=1 - d["delayed"][ix, 2, contract, 1 - side],
    )


def scenario(d, orders, unit, j):
    ix, side = orders["ix"], orders["side"]
    entry = orders["entry"][:, j]
    ok = np.isfinite(entry) & (entry <= orders["limit"] + 1e-9)
    cost = entry + fee(entry, unit=unit)
    mark = d["future"][ix, 2]
    change = (1 - 2 * side) * (mark - d["mean"][ix])
    marked = np.where(side, 1 - mark, mark) - cost
    bid = orders["bid"]
    closed = bid - fee(bid, unit=unit) - cost
    paid = d["paid"][ix]
    held = np.where(side, 1 - paid, paid) - cost
    result = {}
    for key, select in (
        ("all", np.ones(len(ix), bool)),
        ("previous", d["season"][ix] == 2026),
        ("recent", d["season"][ix] == 2027),
    ):
        use = select & ok
        result[key] = dict(
            signals=int(select.sum()),
            unseen=int((select & ~np.isfinite(entry)).sum()),
            matched=int(use.sum()),
            marks=int(np.isfinite(mark[use]).sum()),
            exits=int(np.isfinite(bid[use]).sum()),
            signed_move=float(np.nansum(change[use])),
            marked=float(np.nansum(marked[use])),
            round_trip=float(np.nansum(closed[use])),
            held=float(held[use].sum()),
        )
    return result


def run():
    result = dict(plan=checksum(HERE / "value.md"))
    pin = json.loads((ROOT / "results.json").read_text())
    for delay, key in enumerate(("current", "delayed")):
        d = sample(delay)
        path = ROOT / (key + ".npz")
        require(checksum(path) == pin[key]["file"], "different predictions")
        mapping = {(e, t): i for i, (e, t) in enumerate(zip(d["event"], d["time"], strict=True))}
        z = dict(np.load(path))
        ix = np.array([mapping[k] for k in zip(z.pop("event"), z.pop("time"), strict=True)])
        require(len(set(ix)) == len(ix) and np.all(z.pop("training") >= 100), "prediction identity")
        d = {k: v[ix] for k, v in d.items()}
        table = {}
        for model, p in z.items():
            for unit in UNITS:
                selected = first(d, p[:, 2], unit)
                for j, minute in enumerate((1, 3)):
                    table[f"{model}/{unit}/{minute}"] = scenario(d, selected, unit, j)
        result[key] = table
        print(key, {k: v["all"]["signals"] for k, v in table.items() if k.endswith("/100/1")})
    (ROOT / "value.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
