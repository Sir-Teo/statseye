"""W194. Check whether consistent sums improve decisions on the original W191 rows."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conditional.adaptive import adaptive
from research.conditional.aggregate import collapse, forecast
from research.conditional.distribution import players
from research.conditional.forecast import surface
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.possessions.market import tail
from statseye.counts import CountTriple

from .replay import HERE, PREV, ROOT, components, cubes, markets


def issue(tab, ix, data, prior, s, bars, h, d):
    context, _, shift = markets(data, tab, ix, s, bars, h)
    pos = ix[d["index"]]
    use = (d["stat"] == "pra") & d["known"] & context[pos.clip(min=0)]
    require((pos[use] >= 0).all(), "unmapped player")
    ids, rows = np.unique(pos[use], return_inverse=True)
    masses = forecast(data, prior, ids, shift, s)
    times, tables, _ = s
    fitted = []
    cache = {}
    for i in ids:
        t = np.searchsorted(times, data["cut"][i])
        if t not in cache:
            cache[t] = cubes(tables[t])["fitted"]
        parts = components({k: v[i] for k, v in prior.items()}, shift[i])
        p = CountTriple(*parts[:3], cache[t]).sum_mass()
        fitted.append(collapse(p, len(prior["pra"][i])))
    masses["fitted"] = np.array(fitted)
    filtered = {k: v[use] for k, v in d.items()}
    pred = {k: tail(v[rows], filtered["strike"]) for k, v in masses.items()}
    np.testing.assert_array_equal(pred["W24"], filtered["W24"])
    return filtered, pred


def evaluate(d, p, bars, h, ref):
    y = d["paid"]
    q = d["midpoint"]
    require(ref["n"] == len(y), "W191 sample drift")
    for k in ("W24", "independent", "cross", "mixture"):
        require(ref["mse"][k] == ((p[k] - y) ** 2).mean(), "W191 drift")
    driver = dict(normal_all=p["fitted"])
    p["fixed"] = q + 0.1 * (p["fitted"] - q)
    p["adaptive"], w = adaptive(d, driver)
    delayed, _ = adaptive(d, driver, lag=48 * 3600)
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    other = dict(d, paid=np.where(d["ready"] > pivot, 1 - y, y))
    after, _ = adaptive(other, driver)
    np.testing.assert_array_equal(after[early], p["adaptive"][early])
    changed = int((after != p["adaptive"]).sum())
    require(changed > 0, "inactive corruption test")
    pairs = [(k, "midpoint") for k in p] + [
        ("fitted", k) for k in ("W24", "independent", "mixture", "cross")
    ]
    loss = {k: (v - y) ** 2 for k, v in dict(midpoint=q, **p).items()}
    tests = paired(d, loss, pairs)
    return dict(
        n=len(y),
        tests=tests,
        mse={k: v.mean() for k, v in loss.items()},
        weight=w.mean(),
        delayed=((delayed - y) ** 2).mean(),
        changed=changed,
        unchanged=int(early.sum()),
        execution=simulate(d, execution_data(d, bars, h), p, tests, audit=True),
    )


def run():
    tab, a, bars = inputs()
    data, ix, prior = players(tab)
    s = surface()
    results = {}
    ref = json.loads((PREV / "payout.json").read_text())["results"]
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        filtered, p = issue(tab, ix, data, prior, s, bars, h, d)
        r = results[str(h)] = evaluate(filtered, p, bars, h, ref[str(h)])
        print(h, r["n"], r["mse"], r["execution"]["passed"], flush=True)
    write(
        ROOT / "payout.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            reference=checksum(PREV / "payout.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
