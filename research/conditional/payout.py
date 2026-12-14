"""W191. Full settlement replay on the aggregate with component prices available."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.possessions.market import tail

from .adaptive import adaptive
from .aggregate import forecast
from .distribution import condition, players
from .forecast import HERE, ROOT, snapshot, surface


def issue(d, tab, ix, data, prior, s, bars, h):
    q, var = snapshot(bars, h)
    omit = tab["stat"] == "pra"
    counts, shifts, _ = condition(
        data, tab, ix, np.where(omit, np.nan, q), np.where(omit, 1.0, var), s, False
    )
    positions = ix[d["index"]]
    use = (d["stat"] == "pra") & d["known"] & (counts[positions.clip(min=0)].sum(1) > 0)
    require((positions[use] >= 0).all(), "unknown player")
    ids, rows = np.unique(positions[use], return_inverse=True)
    masses = forecast(data, prior, ids, shifts["all"], s)
    filtered = {k: v[use] for k, v in d.items()}
    pred = {k: tail(v[rows], filtered["strike"]) for k, v in masses.items()}
    np.testing.assert_array_equal(pred["W24"], filtered["W24"])
    return filtered, pred


def evaluate(d, p, bars, h):
    y = d["paid"]
    q = d["midpoint"]
    model = dict(normal_all=p["mixture"])
    p["fixed"] = q + 0.1 * (p["mixture"] - q)
    p["adaptive"], w = adaptive(d, model)
    delayed, _ = adaptive(d, model, lag=48 * 3600)
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    other = dict(d, paid=np.where(d["ready"] > pivot, 1 - y, y))
    after, _ = adaptive(other, model)
    np.testing.assert_array_equal(p["adaptive"][early], after[early])
    changed = int((p["adaptive"] != after).sum())
    require(changed > 0, "inactive audit")
    pairs = [(k, "midpoint") for k in p] + [("mixture", k) for k in ("independent", "W24", "cross")]
    pred = dict(midpoint=q, **p)
    loss = {k: (v - y) ** 2 for k, v in pred.items()}
    tests = paired(d, loss, pairs)
    played = d["played"]
    conditional = {k: ((v[played] - d["actual"][played]) ** 2).mean() for k, v in pred.items()}
    if h == 14:
        pin = json.loads((HERE / "aggregate.json").read_text())["results"]["contracts"]
        require(pin["n"] == played.sum(), "different contracts")
        for k, value in pin["brier"].items():
            require(value == conditional[k], "conditional score drift")
    trial = simulate(d, execution_data(d, bars, h), p, tests, audit=True)
    return dict(
        n=len(q),
        played=int(played.sum()),
        conditional=conditional,
        tests=tests,
        mse={k: v.mean() for k, v in loss.items()},
        delayed=((y - delayed) ** 2).mean(),
        weight=w.mean(),
        changed=changed,
        unchanged=int(early.sum()),
        execution=trial,
    )


def run():
    tab, a, bars = inputs()
    data, ix, prior = players(tab)
    s = surface()
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        filtered, p = issue(d, tab, ix, data, prior, s, bars, h)
        r = results[str(h)] = evaluate(filtered, p, bars, h)
        print(h, r["n"], r["mse"], r["execution"]["passed"], flush=True)
    write(
        ROOT / "payout.json",
        dict(
            plan=checksum(HERE / "payout.md"),
            aggregate=checksum(HERE / "aggregate.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
