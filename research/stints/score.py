"""Paired starter diagnostics, conditional distributions and minutes error."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary
from research.frontier.counts import STATS5
from research.redistribution.features import HERE as W11
from research.redistribution.features import ROOT as P11
from research.redistribution.score import comparison, distributions

from .fit import PRE, panel
from .source import HERE, ROOT, save


def load(oracle=False):
    d, base, w4 = panel()
    pin = json.loads((HERE / "fit.json").read_text())
    for k in ("means", "start"):
        require(checksum(ROOT / f"{k}.npz") == pin[k], "forecast drift")
    with np.load(ROOT / "means.npz") as f:
        means = {k: f[k] for k in ("W11", *PRE)}
        if oracle:
            means["hindsight"] = f["hindsight"]
    require(np.array_equal(means["W11"], base), "W11 alignment")
    return d, means, w4, dict(np.load(ROOT / "start.npz"))


def starters(d, p, m):
    y = d["starter"].astype(float)
    predictions = {k: p[k] for k in ("rate", "independent", "slots", "delayed")}
    brier = {k: (v - y) ** 2 for k, v in predictions.items()}
    return dict(
        n=int(m.sum()),
        starters=int(y[m].sum()),
        scores={k: binary(v[m], y[m]) for k, v in predictions.items()},
        vs_rate=comparison(d, brier, m, "rate"),
        vs_independent=comparison(d, brier, m, "independent"),
    )


def point(d, means, m, unconditional=False):
    use = np.s_[m] if unconditional else m & (d["y"][:, 0] > 0)
    weights = d["play"] if unconditional else np.ones(len(m))
    metrics = {}
    for j, name in ((0, "minutes"), (1, "points"), (6, "attempts")):
        loss = {k: np.abs(v[:, j] * weights - d["y"][:, j]) for k, v in means.items()}
        metrics[name] = dict(
            mae={k: a[use].mean() for k, a in loss.items()},
            vs_W11=comparison(d, {k: v for k, v in loss.items() if k != "hindsight"}, use, "W11"),
            hindsight_vs_slots=comparison(
                d, {k: loss[k] for k in ("slots", "hindsight")}, use, "slots"
            ),
        )
    return dict(n=int(use.sum()), **metrics)


def evaluate(d, means, p, scores):
    main = (d["year"] == 2025) | (d["year"] == 2026)
    groups = dict(
        primary=main,
        prior=d["year"] == 2025,
        later=d["year"] == 2026,
        partial=d["year"] == 2027,
        news=main & d["changed"],
        regular=main & (d["role"][:, 1] > 0.8),
        reserve=main & (d["role"][:, 1] < 0.2),
        mixed=main & (d["role"][:, 1] >= 0.2) & (d["role"][:, 1] <= 0.8),
    )
    pre = {k: scores[k] for k in ("W11", *PRE)}
    results = {}
    for group, m in groups.items():
        played = m & (d["y"][:, 0] > 0)
        avg = {k: v[played].mean(axis=0) for k, v in scores.items()}
        tests = {
            k: comparison(d, pre, played, k, True)
            for k in ("W11", "rotation", "calibration", "starts")
        }
        results[group] = dict(
            games=len(np.unique(d["event"][m])),
            starters=starters(d, p, m),
            conditional=point(d, means, m),
            unconditional=point(d, means, m, True),
            rps={k: v.tolist() for k, v in avg.items()},
            relative={k: (v / avg["W11"] - 1).tolist() for k, v in avg.items()},
            tests=tests,
            hindsight_vs_slots=comparison(
                d, {k: scores[k] for k in ("slots", "hindsight")}, played, "slots", True
            ),
        )
        print(
            group,
            int(played.sum()),
            {k: round(float((v / avg["W11"] - 1).mean() * 100), 4) for k, v in avg.items()},
            flush=True,
        )
    gate = {}
    for k, v in results["primary"]["tests"]["W11"]["pairs"].items():
        gate[k] = (
            v["delta"] <= -0.001
            and v["simultaneous"][1] < 0
            and all(results[s]["tests"]["W11"]["pairs"][k]["delta"] < 0 for s in ("prior", "later"))
            and results["partial"]["tests"]["W11"]["pairs"][k]["delta"] <= 0.001
        )
    return dict(gate=gate, results=results, stats=STATS5)


def run():
    d, means, w4, p = load(oracle=True)
    scores = distributions(d, dict(W4=w4, **means))
    del scores["W4"]
    ref = json.loads((W11 / "scores.json").read_text())
    require(checksum(P11 / "rps.npz") == ref["file"], "W11 scores drift")
    with np.load(P11 / "rps.npz") as f:
        require(
            np.array_equal(scores["W11"], f["pairs"], equal_nan=True), "different W11 population"
        )
    result = evaluate(d, means, p, scores)
    np.savez(ROOT / "scores.npz", **scores)
    save("scores", dict(**result, file=checksum(ROOT / "scores.npz")))
    print(result["gate"])


if __name__ == "__main__":
    run()
