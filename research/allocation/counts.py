"""W159. Conditional count distributions and unconditional volume errors."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.frontier.counts import STATS5
from research.redistribution.score import comparison, distributions

from .data import HERE, ROOT, load, w12
from .minutes import chance, forecasts, subsets


def scale(base, m):
    out = base.copy()
    rate = np.clip(1 + 0.5 * (m - base[:, 0]) / np.maximum(8, base[:, 0]), 0.5, 1.5)
    out[:, 0] = m
    out[:, 1:8] *= rate[:, None]
    return out


def run():
    d, w4 = load()
    q = forecasts()
    arms = ("learned", "preserve15", "preserve5")
    means = {"slots": d["base"], **{k: scale(d["base"], q[k]) for k in arms}}
    scores = distributions(d, dict(W4=w4, **means))
    del scores["W4"]
    ref = json.loads((w12.HERE / "scores.json").read_text())
    require(ref["file"] == checksum(w12.ROOT / "scores.npz"), "W12 drift")
    with np.load(w12.ROOT / "scores.npz") as f:
        np.testing.assert_allclose(scores["slots"], f["slots"], rtol=0, atol=1e-12)
    results = {}
    for group, mask in subsets(d).items():
        ok = mask & (d["y"][:, 0] > 0)
        if not ok.any():
            continue
        r = results[group] = dict(
            n=int(mask.sum()),
            played=int(ok.sum()),
            rps={k: v[ok].mean(0).tolist() for k, v in scores.items()},
        )
        if group in ("primary", "2025", "2026", "2027"):
            r["tests"] = comparison(d, scores, ok, "slots", True)
        for j, label in ((1, "points"), (6, "attempts")):
            r[label] = {}
            for k, v in means.items():
                err = (v[:, j] * chance(d, k) - d["y"][:, j])[mask]
                r[label][k] = dict(
                    mse=(err**2).mean(),
                    mae=abs(err).mean(),
                    played_mae=abs(v[ok, j] - d["y"][ok, j]).mean(),
                )
    gate = {}
    for k in arms:
        pair = results["primary"]["tests"]["pairs"][k]
        gate[k] = bool(
            pair["delta"] <= -0.001
            and pair["simultaneous"][1] < 0
            and all(results[y]["tests"]["pairs"][k]["delta"] < 0 for y in ("2025", "2026"))
        )
    file = ROOT / "counts.npz"
    np.savez_compressed(file, **scores)
    write(
        ROOT / "counts.json",
        dict(
            minutes=checksum(HERE / "minutes.json"),
            file=checksum(file),
            W12=ref["file"],
            stats=STATS5,
            gate=gate,
            results=results,
        ),
    )
    print(gate, results["primary"]["tests"])


if __name__ == "__main__":
    run()
