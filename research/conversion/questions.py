"""W404–407. Joint probability improvement at decision-time questions."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.universal.tour import TOURS
from statseye.conversion import conversion_joint

from . import data, tennis
from .data import HERE, PANELS, ROOT
from .grade import balanced, differences

PLAN = "e127856715acb146686e45d1752a328660e744abb6232fa951e014f9c206962f"
PAIRS = [("primary", k) for k in ("weighted", "independent", "same")]


def threshold(p):
    tail = p[:, ::-1].cumsum(1)[:, ::-1]
    return 1 + abs(tail[:, 1:] - 0.5).argmin(1)


def collapse(joint, left, right):
    # Accumulate the four disjoint regions directly to retain structural zeros.
    a = np.arange(joint.shape[1]) >= left[:, None]
    b = np.arange(joint.shape[2]) >= right[:, None]
    low = (joint @ (~b)[:, :, None])[:, :, 0]
    high = (joint @ b[:, :, None])[:, :, 0]
    cells = np.column_stack([(x * y).sum(1) for x in (~a, a) for y in (low, high)])
    np.testing.assert_allclose(cells.sum(1), 1, rtol=0, atol=1e-11)
    require((cells >= 0).all(), "negative probability")
    return cells


def predict(p, left, right, a, b):
    results = defaultdict(list)
    exact = defaultdict(list)
    for first in range(0, len(a), 256):
        ix = slice(first, first + 256)
        x, y, r = (p[k][ix] for k in ("a", "b", "primary"))
        joint = conversion_joint(x, r)
        for k, v in (
            ("primary", joint),
            ("weighted", balanced(x, y, weighted=True)),
            ("independent", x[:, :, None] * y[:, None, :]),
            ("same", x[:, :, None] * joint.sum(1)[:, None, :]),
        ):
            results[k].append(collapse(v, left[ix], right[ix]))
            exact[k].append(-np.log(v[np.arange(len(x)), a[ix], b[ix]]))
    return (
        {k: np.vstack(v) for k, v in results.items()},
        {k: np.concatenate(v).mean() for k, v in exact.items()},
    )


def score(cells, z):
    out = defaultdict(dict)
    target = np.eye(4)[z]
    for k, p in cells.items():
        out["joint_brier"][k] = np.sum((p - target) ** 2, axis=1)
        out["joint_log"][k] = -np.log(np.maximum(1e-12, p[np.arange(len(z)), z]))
        for name, j in (("both", 3), ("split", 2)):
            y = target[:, j]
            q = p[:, j]
            out[name + "_brier"][k] = (q - y) ** 2
            out[name + "_log"][k] = -np.log(np.maximum(1e-12, np.where(y, q, 1 - q)))
    return out


def run(name):
    tours = name in TOURS
    raw, _ = (tennis if tours else data).load(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    ref = json.loads((HERE / ("tennis-fit.json" if tours else "fit.json")).read_text())
    path = ROOT / (name + "-fit.npz")
    require(checksum(path) == ref[name]["file"], "changed forecasts")
    with np.load(path) as f:
        early = f["early"]
        left, right = (threshold(f[k]) for k in ("a", "b"))
        z = 2 * (d["a"] >= left) + (d["b"] >= right)

        def evaluate(prefix):
            frame = {k: f[prefix + k] for k in ("a", "b", "primary")}
            return predict(frame, left, right, d["a"], d["b"])

        cells, exact = evaluate("")
        lag = score(evaluate("lag_")[0], z)
    weighted = json.loads((HERE / "controls.json").read_text())["panels"][name]["joint"]["means"]
    original = json.loads((HERE / ("tennis.json" if tours else "grade.json")).read_text())[
        "panels"
    ][name]["results"]["joint"]["means"]
    for k in ("primary", "weighted", "independent"):
        expected = (weighted if k == "weighted" else original)[k]
        np.testing.assert_allclose(exact[k], expected, rtol=0, atol=1e-13)
    results = {m: differences(d, v, lag[m], early, PAIRS) for m, v in score(cells, z).items()}
    for key in ("joint", "both", "split"):
        print(
            name,
            key,
            [
                (round(t["delta"], 7), t["passed"])
                for t in results[key + "_brier"]["tests"].values()
            ],
            flush=True,
        )
    return dict(
        chances=np.quantile(left, [0, 0.5, 1]).tolist(),
        successes=np.quantile(right, [0, 0.5, 1]).tolist(),
        n=len(z),
        actual=np.eye(4)[z].mean(0).tolist(),
        means={k: v.mean(0).tolist() for k, v in cells.items()},
        results=results,
    )


if __name__ == "__main__":
    require(checksum(HERE / "questions.md") == PLAN, "protocol drift")
    out = {k: run(k) for k in (*PANELS, *TOURS)}
    write(
        ROOT / "questions.json",
        dict(plan=PLAN, source=checksum(HERE / "controls.json"), panels=out),
    )
