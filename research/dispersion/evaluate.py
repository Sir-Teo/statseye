"""Paired distribution tests and time-locked gate."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import STATS5
from research.redistribution.score import comparison
from research.stints.source import ROOT as P12

from .forecasts import KEYS, load
from .risk import HERE, ROOT, save


def passed(results, key):
    item = results["primary"]["vs_W12"]["pairs"][key]
    return (
        item["delta"] <= -0.001
        and item["simultaneous"][1] < 0
        and all(results[k]["vs_W12"]["pairs"][key]["delta"] < 0 for k in ("prior", "later"))
        and results["partial"]["vs_W12"]["pairs"][key]["delta"] <= 0.001
    )


def run():
    d, _, _, _, risk = load()
    pin = json.loads((HERE / "forecasts.json").read_text())
    require(
        checksum(ROOT / "scores.npz") == pin["files"]["scores"]
        and checksum(HERE / "risk.json") == pin["risk"],
        "score drift",
    )
    scores = dict(np.load(ROOT / "scores.npz"))
    require(set(scores) == set(KEYS), "missing variants")
    with np.load(P12 / "scores.npz") as f:
        scores["W11"] = f["W11"][-len(d["year"]) :]
    main = np.isin(d["year"], [2025, 2026])
    groups = dict(
        primary=main,
        prior=d["year"] == 2025,
        later=d["year"] == 2026,
        partial=d["year"] == 2027,
        news=main & d["changed"],
        high=main & (risk["risk"][:, 0] >= 5.5),
        uncertain=main & (d["chance"] > 0.2) & (d["chance"] < 0.8),
    )
    results = {}
    for group, mask in groups.items():
        use = mask & (d["y"][:, 0] > 0)
        require(all(np.isfinite(v[use]).all() for v in scores.values()), "missing score")
        avg = {k: v[use].mean(0) for k, v in scores.items()}
        detail = dict(
            n=int(use.sum()),
            games=len(np.unique(d["event"][use])),
            scores={k: v.tolist() for k, v in avg.items()},
            relative={k: (v / avg["W12"] - 1).tolist() for k, v in avg.items()},
        )
        for ref in ("W12", "W11", "role", "memory"):
            detail["vs_" + ref] = comparison(
                d, {k: v for k, v in scores.items() if k != "W11" or ref == "W11"}, use, ref, True
            )
        results[group] = detail
        print(
            group,
            detail["n"],
            {k: round(np.mean(v) * 100, 4) for k, v in detail["relative"].items()},
        )
    gate = {k: passed(results, k) for k in KEYS[1:]}
    save(
        "evaluation",
        dict(stats=STATS5, results=results, gate=gate, forecasts=checksum(HERE / "forecasts.json")),
    )
    print(gate)


if __name__ == "__main__":
    run()
