"""W221–222. Compare conditional probability, settlement, execution and price changes."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conditional.adaptive import adaptive
from research.flow.features import mid
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, execution_data, inputs
from research.lateprops.response import carry
from research.linked.movement import issue

from .peers import lookup, read, selected
from .roles import HERE, ROOT
from .scores import retrieve


def metrics(d, p, label):
    forecasts = dict(midpoint=d["midpoint"], **p)
    loss = {k: (v - label) ** 2 for k, v in forecasts.items()}
    pairs = [(k, "midpoint") for k in p]
    if "peers" in p:
        pairs += [("peers", "combined"), ("combined", "personal"), ("lineup_team", "combined")]
    return dict(
        n=int(np.isfinite(label).sum()),
        mse={k: np.nanmean(v) for k, v in loss.items()},
        tests=paired(d, loss, pairs),
    )


def settlement(d, raw, revision="peers"):
    p = {}
    audit = {}
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    changed = dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"]))
    for k, v in raw.items():
        driver = dict(normal_all=v)
        p[k], weights = adaptive(d, driver)
        delayed, _ = adaptive(d, driver, lag=48 * 3600)
        altered, _ = adaptive(changed, driver)
        np.testing.assert_array_equal(p[k][early], altered[early])
        differences = int((p[k] != altered).sum())
        require(differences > 0, "inactive perturbation")
        audit[k] = dict(
            mean=weights.mean(),
            early=int(early.sum()),
            changed=differences,
            lag_mse=((delayed - d["paid"]) ** 2).mean(),
        )
    p["revision"] = np.clip(
        d["midpoint"] + np.clip(raw[revision] - raw["combined"], -0.08, 0.08), 0, 1
    )
    return p, audit


def movement(d, raw, bars, h):
    q = d["midpoint"]
    path = bars[d["index"], 31 - h : 36 - h]
    target = mid(path[:, -1])
    gap = raw["peers"] - raw["combined"]
    p, audit = issue(d, dict(learned=gap[:, None]), target, 5)
    p["full"] = np.clip(q + gap, 0, 1)
    held = mid(carry(d["ask"], path)[:, -1])
    return dict(audit=audit, exact=metrics(d, p, target), carried=metrics(d, p, held))


def run():
    tab, a, bars = inputs()
    pos = lookup(retrieve()[0], tab)
    previous = json.loads((HERE.parent / "teamplay/market.json").read_text())["results"]
    results = {}
    for h in LEADS:
        d, _ = selected(tab, a, bars, h, pos)
        old, _ = selected(tab, a, bars[:, : 31 - h], h, pos)
        for k in d:
            np.testing.assert_array_equal(d[k], old[k])
        raw = read(d, h)
        p, audit = settlement(d, raw)
        conditional = metrics(d, raw, d["actual"])
        payout = metrics(d, p, d["paid"])
        ref = previous[str(h)]
        for k, row in (("conditional", conditional), ("payout", payout)):
            np.testing.assert_allclose(
                row["mse"]["midpoint"], ref[k]["late_vs_midpoint"]["base"], atol=1e-12, rtol=0
            )
        np.testing.assert_allclose(
            conditional["mse"]["W202"],
            ref["conditional"]["late_vs_midpoint"]["model"],
            atol=1e-12,
            rtol=0,
        )
        execution = simulate(d, execution_data(d, bars, h), p, payout["tests"], audit=h == 14)
        trend = movement(d, raw, bars, h)
        results[str(h)] = dict(
            conditional=conditional, payout=payout, audit=audit, execution=execution, movement=trend
        )
        print(h, conditional["mse"], payout["mse"], trend["exact"]["mse"], flush=True)
    passed = {k: all(v["execution"]["passed"][k] for v in results.values()) for k in p}
    write(
        ROOT / "market.json",
        dict(peers=checksum(HERE / "peers.json"), results=results, passed=passed),
    )


if __name__ == "__main__":
    run()
