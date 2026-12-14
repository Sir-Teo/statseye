"""W51. Propagate pregame role probabilities through W12's weekly replay."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import STATS5
from research.redistribution.fit import rolling
from research.redistribution.score import distributions
from research.stints.fit import basic, versions
from research.stints.score import load
from research.stints.source import HERE as W12
from research.stints.source import ROOT as CACHE
from research.walkforward.clock import monday

from .audit import ROOT, compare, save
from .roles import FIXED


def means(d, b, p):
    roles = ROOT / "roles.npz"
    require(
        checksum(roles) == json.loads((ROOT / "roles.json").read_text())["panel"], "roles drift"
    )
    z = basic(b, d["play"], d["club"])
    use = d["year"] >= 2024
    result = {}
    with np.load(roles) as f:
        inputs = {"slots": p["conditional"], **{k: f[k][:, 2] for k in FIXED}}
    for k, q in inputs.items():
        x = versions(z[use], b[use], d["play"][use], d["role"][use], d["stint"][use], q[use])[
            "slots"
        ]
        pred, windows = rolling(d["cut"][use], d["ready"][use], x, b[use], d["y"][use])
        result[k] = b.copy()
        result[k][use] = pred
        print(k, len(pred), len(windows), flush=True)
    return result


def relative(year, week, ref, model):
    # Recompute the ratios in each paired week draw, with equal weight per stat.
    rng = np.random.default_rng(51050)
    draws = np.zeros((10000, 2 * ref.shape[1]))
    for t in np.unique(year):
        sel = year == t
        _, index = np.unique(week[sel], return_inverse=True)
        both = np.column_stack((ref[sel], model[sel]))
        sums = np.column_stack([np.bincount(index, weights=v) for v in both.T])
        n = len(sums)
        draws += rng.multinomial(n, np.full(n, 1 / n), size=len(draws)) @ sums
    a, b = np.hsplit(draws, 2)
    boot = (b / a - 1).mean(1)
    delta = model.mean(0) / ref.mean(0) - 1
    return dict(
        delta=float(delta.mean()),
        stats=delta.tolist(),
        interval=np.quantile(boot, [0.025 / 4, 1 - 0.025 / 4]).tolist(),
    )


def report(d, p, r, m):
    active = m & (d["y"][:, 0] > 0)
    y = d["y"][m, 0]
    mae = {k: np.abs(v[m, 0] * d["play"][m] - y) for k, v in p.items()}
    week = monday(d["cut"])
    year = d["year"]
    return dict(
        candidates=int(m.sum()),
        active=int(active.sum()),
        minutes={k: compare(week[m], mae["slots"], mae[k], 4, year[m]) for k in FIXED},
        rps={
            k: relative(year[active], week[active], r["slots"][active], r[k][active]) for k in FIXED
        },
    )


def run():
    d, old, w4, p = load()
    preds = means(d, old["W11"], p)
    np.testing.assert_allclose(preds["slots"], old["slots"], atol=1e-10, rtol=0)
    scores = distributions(d, dict(W4=w4, **preds))
    pin = json.loads((W12 / "scores.json").read_text())
    require(checksum(CACHE / "scores.npz") == pin["file"], "score drift")
    with np.load(CACHE / "scores.npz") as f:
        np.testing.assert_allclose(scores["slots"], f["slots"], equal_nan=True, atol=1e-10, rtol=0)
    outputs = {}
    for k, m in {
        "main": np.isin(d["year"], [2025, 2026]),
        **{str(t): d["year"] == t for t in (2025, 2026, 2027)},
    }.items():
        outputs[k] = report(d, preds, scores, m)
        print(k, outputs[k], flush=True)
    np.savez(ROOT / "means.npz", **preds)
    save("counts", dict(panel=checksum(ROOT / "means.npz"), stats=STATS5, reports=outputs))


if __name__ == "__main__":
    run()
