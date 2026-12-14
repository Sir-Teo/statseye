"""Full-panel W4 probability replay, including the DNP contracts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import execution, game_tests, nested, price_models
from research.dynamic.state import DAY
from research.dynamic.state import ROOT as W2
from research.dynamic.transfer import probability
from research.edge.archive import delayed
from research.edge.models import week_start
from research.edge.selection import build
from research.next.joint import design, predict
from research.tight.analysis import paired
from research.tight.fetch import previous
from research.walkforward.clock import blocks
from research.walkforward.longrun import sample
from research.walkforward.props import imply, panel, player_lags

from .forecast import HERE, ROOT


def align(d):
    ref = json.loads((ROOT / "fit.json").read_text())
    require(checksum(ROOT / "means.npz") == ref["means"], "forecast changed")
    a = sample()
    ids = np.flatnonzero(a["year"][a["pg"]] == 2027)
    lookup = {(a["event"][a["pg"][i]], a["pids"][i]): i for i in ids}
    ix = np.array([lookup[k] for k in zip(d["event"], d["pid"], strict=True)])
    require(np.array_equal(a["cut"][a["pg"][ix]], d["cut"]), "wrong time")
    with np.load(W2 / "means.npz") as f:
        flags = f["flags"][ix]
    results = {}
    with np.load(ROOT / "means.npz") as m:
        for k in ("stack", "direct"):
            results[k] = probability(a, m[k], 2027, ix, d["stat"], d["threshold"])
    return results, flags


def incremental(d, signal, ind):
    t, y, q = d["cut"], d["y"], d["midpoint"]
    release = np.where(np.isfinite(y), np.maximum(t + 45000, d.get("received", t)), np.inf)
    base = design(q, d["own"], signal, d["news"], d["stat"])["revision"]
    x = np.column_stack((base, player_lags(d, release), ind - d["own"]))
    gram = 10 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    pred = np.full(len(q), np.nan)
    for ts, ix, add in blocks(t, release):
        gram += x[add].T @ x[add]
        rhs += x[add].T @ (y[add] - q[add])
        if ts >= t.min() + 7 * DAY:
            pred[ix] = predict(x[ix], q[ix], np.linalg.solve(gram, rhs))
    return pred


def run():
    rows, d, idx, pmfs, cut, actual = panel()
    inputs, flags = align(d)
    signal = imply(rows, idx, pmfs, cut, actual)
    t, y, q = d["cut"], d["y"], d["midpoint"]
    tight = (d["width"] <= 0.01 + 1e-10) & (d["age"] >= 0) & (d["age"] <= 120)
    outer = week_start(t) >= t.min() + 21 * DAY
    b = outer & tight & np.isfinite(y)
    original = previous()
    keys = {k: i for i, k in enumerate(d["ticker"])}
    mapped = np.array([keys[k] for k in original["ticker"]])
    future = np.full((len(rows), 3, 2), np.nan)
    future[mapped] = delayed(original)[:, :3]
    asks = np.column_stack((q + d["width"] / 2, 1 - q + d["width"] / 2))
    offers, prices, _, paid, _ = build()
    ix = np.array([keys[r[4]] for r in offers])
    require(
        b.sum() == 5209 and len(ix) == 5253 and set(ix) == set(np.flatnonzero(outer & tight)),
        "population drift",
    )
    future[ix] = prices[:, :3]
    result = dict(plan=checksum(HERE / "followup.md"), runs={})
    saved = {}
    for name, ind in inputs.items():
        with np.load(ROOT / "props.npz") as f:
            require(
                np.array_equal(f["ticker"], original["ticker"])
                and np.allclose(ind[mapped], f[name], rtol=0, atol=1e-9),
                "sports forecast drift",
            )
        probs, _ = price_models(d, signal, ind, flags)
        select, trade, extra, choices = nested(d, probs, asks, future, tight, outer)
        probs.update(
            nested_accuracy=select, nested_cost=trade, increment=incremental(d, signal, ind)
        )
        stats = execution(d, probs, extra, ix, asks, future, paid)
        scores = paired(d["event"][b], t[b], y[b], {k: v[b] for k, v in probs.items()}, detail=True)
        result["runs"][name] = dict(
            scores=scores, comparisons=game_tests(d, b, probs), execution=stats, choices=choices
        )
        saved.update({name + "_" + k: v for k, v in probs.items()})
        saved[name + "_extra"] = extra
        print(name, scores["brier"])
        for k in ("nested_cost", "dynamic_lag", "increment"):
            print(k, [round(v["net"], 2) for v in stats[k].values()])
    np.savez(ROOT / "market.npz", ticker=d["ticker"], **saved)
    result["forecast"] = checksum(ROOT / "market.npz")
    (ROOT / "market.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
