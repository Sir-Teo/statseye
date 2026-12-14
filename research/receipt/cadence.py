"""Counterfactual duplicate-report sensitivity, without a single changed player status."""

import json

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.metrics import binary
from research.frontier.counts import get
from research.participation.data import COLS, LEADS
from research.participation.fit import panel, reference, roster
from research.participation.score import paired

from .transport import CACHE, HERE, W9, mask_path, save


def perturb(path, *, count=False, fresh=False, short=False):
    z = path.copy()
    j = len(COLS)
    active = path[:, 0] > 0
    listed = active & (path[:, 1:6].sum(axis=1) > 0)
    if count:
        z[active, j + 1] = 12
    if fresh:
        z[active, j] = np.minimum(z[active, j], 13.0)
        z[listed, j + 4] = np.minimum(z[listed, j + 4], 13.0)
    if short:
        z[listed, j + 3] = np.minimum(z[listed, j + 3], 360.0)
    return z


def predict(model, x):
    require(np.isfinite(x).all(), "nonfinite input")
    logits = np.full(len(x), model["bias"], float)
    for tree in model["trees"]:
        stack = [(0, np.arange(len(x)))]
        while stack:
            i, idx = stack.pop()
            if len(tree[i]) == 1:
                logits[idx] += tree[i][0]
            else:
                col, split, left, right = tree[i]
                use = x[idx, col] <= split
                stack.extend([(left, idx[use]), (right, idx[~use])])
    return expit(logits)


def run():
    d = panel()
    ix, r = reference(d)
    year = r["year"]
    pin = json.loads((W9 / "fit.json").read_text())
    require(checksum(CACHE / "forecasts.npz") == pin["file"], "forecast drift")
    with np.load(CACHE / "forecasts.npz") as f:
        p = dict(B1=f["32_B1"][ix], full=f["32_full"][ix])
    g = d["pg"][ix]
    x = d["px"][ix].copy()
    path = d["paths"][LEADS.index(32), ix]
    x[:, COLS] = path[:, : len(COLS)]
    h = d["history"][ix]
    team = 2 * g + get(x, "home").astype(int)
    active = path[:, 0] > 0
    cases = dict(
        original={},
        count=dict(count=True),
        fresh=dict(fresh=True),
        repeated=dict(count=True, fresh=True),
        short=dict(count=True, fresh=True, short=True),
    )
    for name, options in cases.items():
        z = perturb(path, **options)
        require(
            np.array_equal(z[~active], path[~active])
            and np.array_equal(mask_path(z, compact=True), mask_path(path, compact=True)),
            "changed control",
        )
        features = roster(x, h, z, team)
        result = p["full"].copy()
        for season in (2025, 2026, 2027):
            forest = CACHE / f"forest-{season}.json"
            require(checksum(forest) == pin["fits"][str(season)]["model"], "model drift")
            idx = active & (year == season)
            result[idx] = predict(json.loads(forest.read_text())["full"], features[idx])
        if name == "original":
            require(np.allclose(result, p["full"], rtol=0, atol=1e-10), "W9 mismatch")
        else:
            p[name] = result
    reference32 = json.loads((HERE / "transport.json").read_text())["results"]["32"]
    groups = dict(primary=year < 2027, prior=year == 2025, later=year == 2026, partial=year == 2027)
    y = (r["minutes"] > 0).astype(float)
    output = {}
    for name, m in groups.items():
        scores = {k: binary(v[m], y[m]) for k, v in p.items()}
        for k in ("B1", "full"):
            require(scores[k] == reference32[name]["scores"][k], "control drift")
        shifts = {}
        for k in ("count", "fresh", "repeated", "short"):
            movement = np.abs(p[k][m] - p["full"][m])
            shifts[k] = dict(
                mean=movement.mean(),
                p95=np.quantile(movement, 0.95),
                maximum=movement.max(),
                over5=int((movement > 0.05).sum()),
                over10=int((movement > 0.10).sum()),
            )
        output[name] = dict(
            n=int(m.sum()),
            scores=dict(scores, compact=reference32[name]["scores"]["compact"]),
            vs_B1=paired(r, y, p, m, "B1", lambda a, b: (a - b) ** 2),
            vs_full=paired(r, y, p, m, "full", lambda a, b: (a - b) ** 2),
            movement=shifts,
        )
        print(name, {k: round(float(v["brier"]), 6) for k, v in scores.items()}, shifts["repeated"])
    save("cadence", dict(plan=checksum(HERE / "cadence.md"), results=output))


if __name__ == "__main__":
    run()
