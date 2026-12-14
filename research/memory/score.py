"""W208 and W211. Compare full distributions and separate opportunity from conversion."""

import json

import numpy as np

from research.allocation.minutes import subsets
from research.arena.data import checksum
from research.combinations.source import write
from research.frontier.counts import STATS5
from research.redistribution.score import comparison, distributions

from .data import HERE, ROOT, load

MAIN = ("W166", "context", "errors", "full")
PROBES = ("W166", "errors", "attempts", "conversion", "full", "delayed")


def compare(d, loss, mask, names, ref="W166", relative=True):
    return comparison(d, {k: loss[k] for k in names}, mask, ref, relative)


def summary(d, means, loss):
    groups = subsets(d)
    groups["bench"] = groups["primary"] & ~groups["regular"]
    minutes = {k: (d["15"] * v[:, 0] - d["y"][:, 0]) ** 2 for k, v in means.items()}
    shots = {k: (v[:, 6] - d["y"][:, 6]) ** 2 for k, v in means.items()}
    results = {}
    prior = json.loads((HERE.parent / "allocation/regulars.json").read_text())["results"]
    for name in ("primary", "2025", "2026", "2027", "regular", "bench", "mate15", "own15", "news"):
        mask = groups[name]
        played = mask & (d["y"][:, 0] > 0)
        if name in prior:
            np.testing.assert_allclose(
                minutes["W166"][mask].mean(), prior[name]["mse"]["soft"], atol=1e-12, rtol=0
            )
            delta = (loss["W166"][played].mean(0) / loss["slots"][played].mean(0) - 1).mean()
            np.testing.assert_allclose(
                delta, prior[name]["vs_w12"]["pairs"]["soft"]["delta"], atol=1e-12, rtol=0
            )
        summary = {}
        for k in means:
            mean = loss[k][played].mean(0)
            summary[k] = dict(
                minutes_mse=minutes[k][mask].mean(),
                attempts_mse=shots[k][played].mean(),
                rps=mean.tolist(),
                relative=(mean / loss["W166"][played].mean(0) - 1).tolist(),
            )
        r = results[name] = dict(
            n=int(mask.sum()),
            played=int(played.sum()),
            models=summary,
            main=compare(d, loss, played, MAIN),
            minutes=compare(d, minutes, mask, MAIN, relative=False),
            richer=compare(d, loss, played, ("errors", "context", "full"), "full"),
            probes=compare(d, loss, played, PROBES),
            attempts=compare(d, shots, played, PROBES, relative=False),
            threes=compare(d, {k: v[:, 3] for k, v in loss.items()}, played, PROBES),
        )
        print(
            name,
            {k: round(t["delta"] * 100, 4) for k, t in r["probes"]["pairs"].items()},
            flush=True,
        )
    return results


def run():
    d, w4, means = load()
    scores = distributions(d, dict(W4=w4, slots=d["base"], **means))
    results = summary(d, means, scores)
    passed = {}
    for k, t in results["primary"]["main"]["pairs"].items():
        passed[k] = bool(
            t["delta"] <= -0.001
            and t["simultaneous"][1] < 0
            and all(results[y]["main"]["pairs"][k]["delta"] < 0 for y in ("2025", "2026"))
        )
    write(
        ROOT / "score.json",
        dict(fit=checksum(HERE / "fit.json"), stats=STATS5, results=results, passed=passed),
    )
    print(passed, flush=True)


if __name__ == "__main__":
    run()
