"""W163. Same-lead tests of decreasing workload flexibility."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.redistribution.score import comparison, distributions

from .counts import scale
from .data import HERE, ROOT, load
from .minutes import forecasts, reconcile, subsets, total


def protect(m, cap=48):
    return 0.15 + (1 - m / cap) ** 2


def run():
    d, w4 = load()
    q = forecasts()
    m = q["raw"]
    c = d["club"]
    y = d["y"][:, 0]
    per = {}
    adjusted = {}
    before = total(c, d["status30"].sum(1))[c] > 0
    groups = subsets(d)
    groups["listed"] = groups["primary"] & before
    for h, k in (("30", "learned"), ("15", "learned15"), ("5", "learned5"), ("delay", "delay")):
        a = d[h if h != "delay" else "30"]
        pred = reconcile(c, a, m, protect(m), total(c, a * q[k]))
        per[h] = ((a * m - y) ** 2, (a * pred - y) ** 2)
        if h != "delay":
            adjusted[h] = scale(d["base"], pred)
        if h == "15":
            pin = json.loads((HERE / "roles.json").read_text())
            require(checksum(ROOT / "roles.npz") == pin["file"], "role drift")
            with np.load(ROOT / "roles.npz") as f:
                np.testing.assert_array_equal(pred, f["protect"])
    scores = distributions(d, dict(W4=w4, slots=d["base"], **adjusted))
    del scores["W4"]
    with np.load(ROOT / "counts.npz") as f:
        np.testing.assert_array_equal(scores["slots"], f["slots"])
    changes = {h: v - u for h, (u, v) in per.items() if h != "delay"}
    changes["zero"] = np.zeros(len(m))
    results = {}
    for name in ("primary", "2025", "2026", "2027", "listed", "regular", "mate15", "own15"):
        use = groups[name]
        played = use & (y > 0)
        results[name] = dict(
            n=int(use.sum()),
            played=int(played.sum()),
            mse={k: [u[use].mean(), v[use].mean()] for k, (u, v) in per.items()},
            minutes=comparison(d, changes, use, "zero"),
            counts=comparison(d, scores, played, "slots", True),
            by_stat={
                k: (v[played].mean(0) / scores["slots"][played].mean(0) - 1).tolist()
                for k, v in scores.items()
            },
        )
    write(
        ROOT / "transfer.json",
        dict(
            plan=checksum(HERE / "transfer.md"),
            roles=checksum(HERE / "roles.json"),
            results=results,
        ),
    )
    print(results["primary"]["mse"], results["primary"]["counts"])


if __name__ == "__main__":
    run()
