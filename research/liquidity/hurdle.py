"""W116. Compare the scale of predictions with a hypothetical two-sided debit."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.flow.features import mid
from research.linked.movement import simulate
from research.signals.archive import ROOT as HISTORY

from .source import HERE, ROOT, SIGNALS, panel


def forecasts(d):
    pin = json.loads((SIGNALS / "transfer.json").read_text())
    file = HISTORY / "transfer.npz"
    require(
        checksum(file) == pin["file"] and checksum(SIGNALS / "expanded.json") == pin["source"],
        "W103 drift",
    )
    with np.load(file) as f:
        np.testing.assert_array_equal(f["ticker"], d["ticker"])
        np.testing.assert_array_equal(f["carry"], d["midpoint"])
        return {k: f[k] for k in ("price", "sports", "ladder", "both")}


def margins(q, forecast):
    enter = np.column_stack((q, 1 - q)) + 0.005
    exit_price = np.clip(np.column_stack((1 - forecast, forecast)) + 0.005, 0, 1)
    out = {}
    for name, rate, unit in (("gross", 0, 10000), ("fractional", 0.07, 10000), ("cent", 0.07, 100)):
        cost = enter + exit_price
        if rate:
            cost += fee(enter, rate, unit) + fee(exit_price, rate, unit)
        gap = 1 - cost.min(1)
        out[name] = dict(
            positive=int((gap > 1e-10).sum()),
            signals=int((gap >= 0.01 - 1e-10).sum()),
            best=float(gap.max()),
        )
    return out


def direction(d, p):
    z = p - d["midpoint"]
    mark = mid(d["future"][:, 4])
    delta = mark - d["midpoint"]
    paid = d["paid"] - d["midpoint"]
    out = {}
    for k, mask in (
        ("all", abs(z) > 1e-12),
        ("large", abs(z) >= 0.001 - 1e-12),
        ("weak", (abs(z) > 1e-12) & (abs(z) < 0.001 - 1e-12)),
    ):
        for side in (1, -1):
            m = mask & (z * side > 0)
            observed = m & np.isfinite(delta)
            out[k + ("/yes" if side > 0 else "/no")] = dict(
                n=int(m.sum()),
                observed=int(observed.sum()),
                move=float(side * z[m].mean()),
                actual=float(side * delta[observed].mean()),
                settlement=float(side * paid[m].mean()),
            )
    return out


def run():
    d = panel()
    table = {}
    previous = dict(d, width=np.full(len(d["cut"]), 0.01), close=d["future"])
    for k, p in forecasts(d).items():
        q = d["midpoint"]
        gap = abs(p - q)
        results = margins(q, p)
        tests = {
            str(lag) + "/" + rule: simulate(previous, p, lag, rule == "volume")
            for lag in (1, 3)
            for rule in ("volume", "exact")
        }
        require(
            all(
                v["signals"] == results["cent"]["signals"]
                and abs(v["best_projected"] - results["cent"]["best"]) < 1e-10
                for v in tests.values()
            ),
            "W82 mismatch",
        )
        table[k] = dict(
            margins=results,
            tests=tests,
            median=float(np.median(gap)),
            p99=float(np.quantile(gap, 0.99)),
            maximum=float(gap.max()),
            zero=int((gap <= 1e-12).sum()),
            direction=direction(d, p),
        )
        print(k, results, flush=True)
    write(
        ROOT / "hurdle.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            source=checksum(SIGNALS / "transfer.json"),
            n=len(d["cut"]),
            results=table,
        ),
    )


if __name__ == "__main__":
    run()
