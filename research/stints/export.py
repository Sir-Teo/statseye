"""Freeze projection coefficients and verify partial-season inference against the replay."""

import json

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.players import rps
from research.arena.rotation import raw
from research.frontier.counts import STATS5, context, fit_threshold
from research.redistribution.export import FREEZE, distributions, fit, project
from research.redistribution.score import combine
from research.walkforward.clock import monday

from .fit import basic, slots, versions
from .score import load
from .source import HERE, ROOT, save

FILE = ROOT / "pilot.npz"


def features(tree, base, play, club, role, stint, start):
    z = basic(base, play, club)
    p = expit([raw(tree, v) for v in np.column_stack((z, role, stint))])
    marginal, conditional = slots(club, play, p)
    return versions(z, base, play, role, stint, conditional, start), marginal


def run():
    d, means, w4, p = load(oracle=True)
    pin = json.loads((HERE / "fit.json").read_text())
    require(
        checksum(ROOT / "starter.json") == pin["starter"] and d["ready"].max() <= FREEZE,
        "invalid model",
    )
    tree = json.loads((ROOT / "starter.json").read_text())
    regular = d["year"] >= 2024
    b = means["W11"]
    play = d["play"]
    club = d["club"]
    role, stint = d["role"], d["stint"]
    z = basic(b, play, club)
    designs = versions(z, b, play, role, stint, p["conditional"], d["starter"])
    te = d["year"] == 2027
    test, marginal = features(
        tree, b[te], play[te], club[te], role[te], stint[te], d["starter"][te]
    )
    require(np.allclose(marginal, p["slots"][te], rtol=0, atol=1e-10), "starter export drift")
    weeks = monday(d["cut"])
    saved = {}
    keys = ("slots", "hindsight")
    for key in keys:
        use = regular & (d["y"][:, 0] > 0)
        for week in sorted(set(weeks[te])):
            beta, bias = fit(designs[key], d["y"], b, use & (d["ready"] <= week))
            m = weeks[te] == week
            pred = project(dict(beta=beta, bias=bias), b[te][m], test[key][m])
            require(np.allclose(pred, means[key][te][m], atol=1e-8, rtol=0), "projection mismatch")
        saved[key + "_beta"], saved[key + "_bias"] = fit(designs[key], d["y"], b, use)
    a, index, forecasts = combine(d, dict(W4=w4, **{k: means[k] for k in keys}))
    year = a["year"][a["pg"]]
    t = a["cut"][a["pg"]]
    y = a["py"]
    train = (
        (year >= 2018)
        & (year < 2027)
        & (a["ready"][a["pg"]] < t[year == 2027].min())
        & (y[:, 0] > 0)
    )
    positive = te & (d["y"][:, 0] > 0)
    x = a["px"][index[positive]]
    require(
        checksum(ROOT / "scores.npz") == json.loads((HERE / "scores.json").read_text())["file"],
        "score drift",
    )
    for key in keys:
        sub = {}
        for j, stat in enumerate(STATS5, 1):
            model = fit_threshold(
                forecasts[key][train, j], y[train, j], context(a["px"][train], stat)
            )
            sub.update({stat + "_" + k: v for k, v in model.items()})
        mass = distributions(sub, x, means[key][positive])
        scores = np.column_stack(
            [rps(mass[k], d["y"][positive, j]) for j, k in enumerate(STATS5, 1)]
        )
        with np.load(ROOT / "scores.npz") as f:
            require(np.allclose(scores, f[key][positive], atol=1e-10, rtol=0), "score mismatch")
        saved.update({key + "_" + k: v for k, v in sub.items()})
    np.savez(FILE, **saved)
    info = dict(
        artifact=checksum(FILE),
        pilot=checksum(HERE / "pilot.md"),
        starter=pin["starter"],
        forecasts=int(te.sum()),
        scores=int(scores.size * 2),
        train=int(use.sum()),
        freeze=int(FREEZE),
    )
    save("export", info)
    print(info)


if __name__ == "__main__":
    run()
