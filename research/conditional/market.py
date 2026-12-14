"""W180–181. Incremental payout learning plus the frozen W170 cost screen."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.grade import influence, paired, summarize
from research.lateprops.payout import saved
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.linked.corrections import adjust
from research.linked.movement import interact

from .forecast import HERE, MODELS, ROOT, load


def designs(d, x, recovered):
    q = d["midpoint"]
    stat = d["stat"]
    base = interact(stat, np.nan_to_num(d["W24"] - q))
    extra = {k: interact(stat, np.nan_to_num(recovered[k] - d["W24"])) for k in MODELS}
    related = {k: np.column_stack((base, v)) for k, v in extra.items()}
    all_inputs = np.column_stack((base, *extra.values()))
    return dict(
        W24=base,
        **related,
        stack=all_inputs,
        ladder=np.column_stack((x, base)),
        full=np.column_stack((x, all_inputs)),
    )


def fit(d, design, lag=0):
    return {
        k: adjust(x, d["cut"], d["ready"] + lag, d["midpoint"], d["paid"], floor=0)
        for k, x in design.items()
    }


def evaluate(d, x, r, lead):
    design = designs(d, x, r)
    pred = fit(d, design)
    np.testing.assert_array_equal(pred["W24"], saved(d, lead)[0]["W24"])
    pivot = np.median(d["cut"])
    early = d["cut"] <= pivot
    other = fit(dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"])), design)
    audit = {}
    for k, v in pred.items():
        np.testing.assert_array_equal(v[early], other[k][early])
        audit[k] = int((v != other[k]).sum())
        require(audit[k] > 0, "inert release test")
    q = d["midpoint"]
    pred["fixed"] = q + 0.1 * np.nan_to_num(r["normal_all"] - q)
    loss = {k: (v - d["paid"]) ** 2 for k, v in dict(midpoint=q, **pred).items()}
    pairs = (
        [(k, "midpoint") for k in pred]
        + [(k, "W24") for k in pred if k != "W24"]
        + [("full", "ladder")]
    )
    result = dict(
        n=len(q),
        tests=paired(d, loss, pairs),
        summary=summarize(d, loss),
        audit=audit,
        unchanged=int(early.sum()),
        lagged={k: ((v - d["paid"]) ** 2).mean() for k, v in fit(d, design, 48 * 3600).items()},
        impact={k: influence(d, loss[k] - loss["midpoint"]) for k in pred},
    )
    return pred, result


def run():
    tab, a, bars = inputs()
    results = {}
    for h in LEADS:
        d, x = decision(a, tab, bars, h)
        pred, report = evaluate(d, x, load(d, h)[0], h)
        file = ROOT / f"models{h}.npz"
        np.savez_compressed(file, ticker=d["ticker"], midpoint=d["midpoint"], **pred)
        results[str(h)] = dict(file=checksum(file), **report)
        print(h, report["summary"]["all"]["mse"], flush=True)
    write(ROOT / "market.json", dict(forecast=checksum(HERE / "forecast.json"), results=results))


def execute():
    tab, a, bars = inputs()
    ref = json.loads((HERE / "market.json").read_text())
    require(checksum(HERE / "forecast.json") == ref["forecast"], "forecast changed")
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        path = execution_data(d, bars, h)
        pin = ref["results"][str(h)]
        file = ROOT / f"models{h}.npz"
        require(pin["file"] == checksum(file), "price drift")
        with np.load(file) as f:
            pred = dict(f)
        for k in ("ticker", "midpoint"):
            np.testing.assert_array_equal(pred.pop(k), d[k])
        r = results[str(h)] = simulate(d, path, pred, pin["tests"], audit=h == 14)
        print(h, r["passed"], flush=True)
    gate = {k: all(v["passed"][k] for v in results.values()) for k in results["14"]["passed"]}
    write(
        ROOT / "execution.json",
        dict(market=checksum(HERE / "market.json"), results=results, gate=gate),
    )


if __name__ == "__main__":
    run()
