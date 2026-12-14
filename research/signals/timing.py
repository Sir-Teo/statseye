"""W104–105. Delayed entry and timing under a fixed limit."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.linked.data import interval, subset

from .archive import HERE, ROOT
from .execution import simulate
from .payout import paired
from .transfer import load


def schedule(p, ask, midpoint, move):
    active, side, _ = intents(p, ask, np.ones(len(p), bool))
    wait = np.where(side, move > midpoint, move < midpoint)
    return active & wait


def evaluate(d, move):
    p = {k.removeprefix("payout_"): v for k, v in d.items() if k.startswith("payout_")}
    ref = d["midpoint"]
    loss = {k: (v - d["paid"]) ** 2 for k, v in dict(carry=ref, **p).items()}
    pairs = [(k, "carry") for k in p]
    checks = paired(d["date"], loss, pairs, len(p))
    dates, ix = np.unique(d["date"], return_inverse=True)
    m = len(dates)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)

    def bounds(pnl, family):
        return interval(draws @ np.bincount(ix, weights=pnl), family)

    q = dict(d, later=np.zeros(len(ref), bool))
    extra = subset(q, d["outside"])
    passed = {}
    result = {}
    paths = {}
    for model, f in p.items():
        passed[model] = checks[model + "_vs_carry"]["interval"][1] < 0
        second = {k: r["main"] for k, _, r in simulate(extra, f[d["outside"]])}
        for key, pnl, report in simulate(q, f):
            ci = bounds(pnl, 45)
            result[model + "/" + key] = dict(**report["main"], interval=ci, outside=second[key])
            passed[model] &= ci[0] > 0
            if model == "W24":
                paths[key] = pnl
    require(len(result) == 45, "unexpected policy family")
    wait = schedule(p["W24"], q["ask"], ref, move)
    timing = {}
    good = True
    for rule in ("exact", "volume", "worst"):
        pnl = np.where(wait, paths["3/" + rule], paths["1/" + rule])
        ci = bounds(pnl, 3)
        good &= ci[0] > 0
        comparisons = {}
        for delay in ("1", "3"):
            change = pnl - paths[delay + "/" + rule]
            diff = bounds(change, 6)
            good &= diff[0] > 0
            comparisons[delay] = dict(net_change=float(change.sum()), interval=diff)
        timing[rule] = dict(net=float(pnl.sum()), interval=ci, comparisons=comparisons)
    return dict(
        dates=m,
        scores=checks,
        passed=passed,
        simulation=result,
        waited=int(wait.sum()),
        timing=timing,
        timing_passed=good,
    )


def run():
    d = load()
    pin = json.loads((HERE / "transfer.json").read_text())
    file = ROOT / "transfer.npz"
    require(
        pin["file"] == checksum(file) and pin["source"] == checksum(HERE / "expanded.json"),
        "movement drift",
    )
    with np.load(file) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        report = evaluate(d, f["sports"])
    write(ROOT / "timing.json", dict(report, source=checksum(HERE / "transfer.json")))
    print(report["passed"], report["timing"])


if __name__ == "__main__":
    run()
