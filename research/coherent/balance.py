"""W196. Compare constrained rank dependence to feasible subset allocation."""

import json
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, mass, score
from research.calibration.props import inputs as history
from research.combinations.source import write
from research.conditional.distribution import players
from research.conditional.forecast import surface
from research.lateprops.grade import paired
from research.lateprops.quotes import inputs
from statseye.conditioning import adjust_mass
from statseye.counts import balanced_subset, subset_joint

from .replay import HERE, ROOT, markets


def evaluate(d, prior, s, shift, ref, offset):
    played = d["y"][:, 0] > 0
    frame = {k: d[k][played] for k in ("event", "cut")}
    frame["cut"] = frame["cut"] + offset
    ids = np.flatnonzero(played)
    y = d["y"][ids, 4].astype(int)
    times, tables, _ = s
    names = ("independent", "constrained", "balanced", "weighted")
    probs = {k: np.empty(len(ids)) for k in names}
    marginal = {k: np.empty_like(prior["fg3m"][ids]) for k in names}
    for j, i in enumerate(ids):
        t = np.searchsorted(times, d["cut"][i])
        require(times[t] == d["cut"][i], "clock drift")
        p = adjust_mass(prior["pts"][i], *shift[i, 0])
        f = adjust_mass(prior["fg3m"][i], *shift[i, 3])
        pair = dict(
            independent=np.outer(p, f),
            constrained=subset_joint(p, f, tables[t, 0, 3], units=3),
            balanced=balanced_subset(p, f, units=3),
            weighted=balanced_subset(p, f, units=3, weighted=True),
        )
        for k, v in pair.items():
            probs[k][j] = v[int(d["y"][i, 1]), y[j]]
            marginal[k][j] = v.sum(0)
            require(np.max(abs(v.sum(1) - p)) < 1e-10, "changed total")
        require(
            np.max(abs(marginal["balanced"][j] - marginal["weighted"][j])) < 1e-10, "subset drift"
        )
        if j % 5000 == 0:
            print("balanced", j, len(ids), flush=True)
    change = np.abs(marginal["balanced"] - marginal["independent"]).sum(1) / 2
    report = dict(
        n=len(ids), changed=int((change > 1e-10).sum()), mean_tv=change.mean(), max_tv=change.max()
    )
    values = {"points_threes": {k: -np.log(p) for k, p in probs.items()}}
    for k, p in marginal.items():
        for metric, x in score(p, y).items():
            values.setdefault("fg3m_" + metric, {})[k] = x
    for k, v in values.items():
        require(all(np.isfinite(x).all() for x in v.values()), "nonfinite loss")
        means = {name: x.mean() for name, x in v.items()}
        for name in names[:2]:
            require(abs(means[name] - ref[k]["means"][name]) < 1e-10, "W193 drift")
        report[k] = dict(
            means=means, tests=paired(frame, v, [(b, a) for a, b in combinations(names, 2)])
        )
        print(k, means, flush=True)
    return report


def run():
    tab, _, bars = inputs()
    d, ix, prior = players(tab)
    s = surface()
    ref = json.loads((HERE / "replay.json").read_text())["results"]
    results = {}
    shift = markets(d, tab, ix, s, bars, 14)[2]
    results["all"] = evaluate(d, prior, s, shift, ref["all"], 960)
    data, pin = history()
    for k in ("2026", "2027"):
        use = data["year"] == int(k)
        d = {key: v[use] for key, v in data.items()}
        prior = {key: mass(CACHE, pin, key)[use] for key in STATS}
        results[k] = evaluate(d, prior, s, np.zeros((len(d["cut"]), 5, 2)), ref[k], 0)
    write(
        ROOT / "balance.json",
        dict(
            plan=checksum(HERE / "balance.md"),
            reference=checksum(HERE / "replay.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
