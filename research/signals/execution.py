"""W101. Keep one component decision per ticker, then stress the fill rules."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.linked.data import interval, subset

from .archive import HERE, ROOT
from .panel import features, load


def first(q):
    idx = np.flatnonzero(q["tight"])
    order = idx[np.argsort(q["cut"][idx], kind="stable")]
    _, i = np.unique(q["ticker"][order], return_index=True)
    return order[np.sort(i)]


def simulate(d, p):
    active, side, _ = intents(p, d["ask"], np.ones(len(p), bool))
    ix = np.arange(len(p))
    limit = d["ask"][ix, side]
    payout = np.where(side, 1 - d["paid"], d["paid"])
    for lag in (1, 3, 5):
        for rule in ("exact", "volume", "worst"):
            price = d["worst" if rule == "worst" else "future"][ix, lag - 1, side]
            ok = active & np.isfinite(price) & (price <= limit + 1e-9)
            if rule == "volume":
                ok &= d["volume"][:, lag - 1] >= 1
            elif rule == "worst":
                ok &= np.isfinite(d["worst"][:, lag - 1]).all(1)
            pnl = np.where(ok, payout - price - fee(price), 0.0)

            def summary(mask, ok=ok, pnl=pnl, price=price):
                return dict(
                    eligible=int(mask.sum()),
                    signals=int(active[mask].sum()),
                    matched=int(ok[mask].sum()),
                    net=float(pnl[mask].sum()),
                    gross=float(pnl[mask].sum() + fee(price[ok & mask]).sum()),
                )

            yield f"{lag}/{rule}", pnl, dict(main=summary(~d["later"]), later=summary(d["later"]))


def run():
    ref = json.loads((HERE / "replay.json").read_text())
    require(
        checksum(ROOT / "replay.npz") == ref["file"]
        and ref["panel"] == checksum(HERE / "panel.json"),
        "prediction drift",
    )
    d = load()
    with np.load(ROOT / "replay.npz") as f:
        forecasts = dict(f)
    result = {}
    passed = {}
    dates, ids = np.unique(d["date"], return_inverse=True)
    days = dates[np.unique(ids[~d["later"]])]
    require(np.array_equal(days, dates[: len(days)]), "future dates")
    draws = np.random.default_rng(20261214).multinomial(
        len(days), np.full(len(days), 1 / len(days)), size=20000
    )
    for lag in ("0", "1"):
        q, x = features(d, int(lag))
        for k in ("ticker", "cut", "midpoint"):
            np.testing.assert_array_equal(q[k], forecasts[f"{lag}_{k}"])
        i = first(q)
        eligible = subset(q, i)
        for model in x:
            label = lag + "/" + model
            p = forecasts[f"{lag}_settle_{model}"][i]
            passed[label] = (
                ref["stats"][lag]["payout"]["scores"][model + "_vs_midpoint"]["interval"][1] < 0
            )
            for test, pnl, summary in simulate(eligible, p):
                ix = ~eligible["later"]
                indices = np.searchsorted(days, eligible["date"][ix])
                gain = np.bincount(indices, weights=pnl[ix], minlength=len(days))
                ci = interval(draws @ gain, 54)
                summary["main"]["interval"] = ci
                passed[label] &= ci[0] > 0
                result[label + "/" + test] = summary
    require(len(result) == 54, "execution family")
    write(
        ROOT / "execution.json",
        dict(
            results=result,
            passed=passed,
            dates=len(days),
            predictions=checksum(HERE / "replay.json"),
            plan=checksum(HERE / "plan.md"),
        ),
    )
    print(passed)


if __name__ == "__main__":
    run()
