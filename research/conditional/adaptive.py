"""W184. Estimate the weight on related prices only after settlement."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import one_per_game
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.walkforward.clock import blocks

from .forecast import HERE, ROOT, load, recover, snapshot, surface
from .transfer import fixed


def adaptive(d, p, *, by_stat=False, lag=0):
    q = d["midpoint"]
    gap = np.nan_to_num(p["normal_all"] - q)
    group = np.unique(d["stat"], return_inverse=True)[1] if by_stat else np.zeros(len(q), int)
    n = group.max() + 1
    numerator = np.full(n, 0.2)
    denom = np.full(n, 2.0)
    w = np.empty(len(q))
    for _, ix, past in blocks(d["cut"], d["ready"] + lag):
        numerator += np.bincount(group[past], gap[past] * (d["paid"][past] - q[past]), minlength=n)
        denom += np.bincount(group[past], gap[past] ** 2, minlength=n)
        w[ix] = np.clip(numerator / denom, 0, 1)[group[ix]]
    return q + w * gap, w


def diagnostics(d, p, loss, lagged):
    q = d["midpoint"]
    first = d["cut"] <= np.median(np.unique(d["cut"]))
    _, code, count = np.unique(
        np.column_stack((d["event"], d["pid"])), axis=0, return_counts=True, return_inverse=True
    )
    best = one_per_game(
        np.ones(len(q), bool), np.abs(np.nan_to_num(p["normal_all"] - q)), d["event"]
    )
    subset = dict(
        first=first,
        last=~first,
        player=1 / count[code],
        strongest=best,
        binary=np.isin(d["paid"], [0.0, 1.0]),
        fresh=d["age"] == 0,
    )
    values = dict(loss, lagged=(lagged - d["paid"]) ** 2)
    return {
        k: dict(
            n=int(np.count_nonzero(mask)),
            weight=mask.sum().item(),
            mse={name: np.average(v, weights=mask) for name, v in values.items()},
        )
        for k, mask in dict(full=np.ones(len(q)), **subset).items()
    }


def grade(d, p, lag):
    pred = fixed(d, p)
    weights = {}
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    other = dict(d, paid=np.where(d["ready"] + lag > pivot, 1 - d["paid"], d["paid"]))
    for key, separate in [("adaptive", False), ("stratified", True)]:
        pred[key], w = adaptive(d, p, by_stat=separate, lag=lag)
        changed, _ = adaptive(other, p, by_stat=separate, lag=lag)
        np.testing.assert_array_equal(pred[key][early], changed[early])
        count = int((pred[key] != changed).sum())
        require(count > 0, "inert release audit")
        weights[key] = dict(
            mean=w.mean(),
            quantiles=np.quantile(w, [0, 0.25, 0.5, 0.75, 1]).tolist(),
            changed=count,
            unchanged_early=int(early.sum()),
            by_stat={str(k): w[d["stat"] == k].mean() for k in np.unique(d["stat"])},
        )
    loss = {k: (v - d["paid"]) ** 2 for k, v in dict(midpoint=d["midpoint"], **pred).items()}
    pairs = (
        [(k, "midpoint") for k in pred]
        + [(k, "all") for k in weights]
        + [("all", k) for k in ("W24", "cross", "sibling")]
    )
    return pred, loss, dict(weights=weights, tests=paired(d, loss, pairs))


def run():
    tab, a, bars = inputs()
    s = surface()
    ref = json.loads((HERE / "market.json").read_text())
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        p, _ = load(d, h)
        pred, loss, r = grade(d, p, 0)
        file = ROOT / f"models{h}.npz"
        require(ref["results"][str(h)]["file"] == checksum(file), "W180 drift")
        with np.load(file) as f:
            np.testing.assert_array_equal(f["fixed"], pred["all"])
            np.testing.assert_array_equal(f["ticker"], d["ticker"])
        r["delayed"] = grade(d, p, 48 * 3600)[2]
        prev = recover(d, tab, *snapshot(bars, h + 1), s)[0]
        r["diagnostics"] = diagnostics(d, p, loss, fixed(d, prev)["all"])
        r["execution"] = simulate(d, execution_data(d, bars, h), pred, r["tests"], audit=h == 14)
        results[str(h)] = r
        print(h, r["diagnostics"]["full"], r["execution"]["passed"], flush=True)
    write(
        ROOT / "adaptive.json",
        dict(
            plan=checksum(HERE / "validation.md"),
            market=checksum(HERE / "market.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
