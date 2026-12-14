"""Exploratory fee decomposition and influence checks on the same issued signals."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee, intents
from research.redistribution.market import lines
from research.walkforward.props import panel

from .risk import HERE, ROOT, save


def settled(p, asks, events, times, paid, next_ask):
    report = {}
    coarse = None
    for unit in (100, 10000):
        eligible, side, _ = intents(p, asks, np.ones(len(p), bool), unit=unit)
        i = np.arange(len(p))
        price = next_ask[i, side]
        matched = eligible & (price > 0) & (price < 1) & (price <= asks[i, side] + 1e-9)
        if coarse is None:
            coarse = matched.copy()
            original_side = side.copy()
        require(
            np.all(matched[coarse]) and np.array_equal(original_side[coarse], side[coarse]),
            "lost common quotes",
        )
        gross = np.where(side, 1 - paid, paid) - price
        net = gross - fee(price, unit=unit)
        keys, inverse = np.unique(events[matched], return_inverse=True)
        profits = np.bincount(inverse, weights=net[matched])
        weekly = (times[matched] + 259200) // 604800
        by_week = [float(net[matched][weekly == w].sum()) for w in np.unique(weekly)]
        report[str(unit)] = dict(
            matched=int(matched.sum()),
            net=float(net[matched].sum()),
            fixed_signal_net=float(net[coarse].sum()),
            added=int((matched & ~coarse).sum()),
            added_net=float(net[matched & ~coarse].sum()),
            games=len(keys),
            without_best_three=float(np.sort(profits)[:-3].sum()),
            worst_leave_week=float(sum(by_week) - max(by_week, default=0)),
            one_more_cent=float(net[matched].sum() - 0.01 * matched.sum()),
            weeks=by_week,
        )
    return report


def run():
    _, d, *_ = panel()
    ix, _, asks, future, paid = lines(d)
    reference = json.loads((HERE / "market.json").read_text())
    require(checksum(ROOT / "prices.npz") == reference["prices"], "prices drift")
    result = {}
    with np.load(ROOT / "prices.npz") as f:
        require(np.array_equal(f["ticker"], d["ticker"]), "different tickers")
        for k in ("W12", "risk", "full"):
            out = {}
            for j, delay in enumerate((1, 3, 5)):
                rows = settled(
                    f[k][ix], asks[ix], d["event"][ix], d["cut"][ix], paid, future[ix, j]
                )
                for unit, values in rows.items():
                    label = f"{unit}/{delay}"
                    ref = reference["execution"][k][label]
                    require(
                        values["matched"] == ref["matched"]
                        and abs(values["net"] - ref["net"]) < 1e-9,
                        "execution mismatch",
                    )
                    out[label] = values
            result[k] = out
    save("stress", result)
    print(result["risk"]["10000/3"])
    print(result["full"]["10000/3"])


if __name__ == "__main__":
    run()
