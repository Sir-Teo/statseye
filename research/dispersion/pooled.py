"""Per-archive paired sampling of games and weeks, holding issued signals fixed."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import DELAYS, UNITS
from research.prior.pooled import archives, bootstrap, net

from .risk import HERE, ROOT, save
from .transfer import MODELS

PAIRS = [(k, "midpoint") for k in (*MODELS, *("sports_" + k for k in MODELS))]
PAIRS.extend(
    [
        ("full", "W12"),
        ("risk", "W12"),
        ("sports_full", "sports_W12"),
        ("sports_risk", "sports_W12"),
        ("full", "W4_lag"),
    ]
)
SETTINGS = [(k, u, j) for k in MODELS for u in UNITS for j in range(3)]


def align(d, prior):
    ref = json.loads((HERE / ("transfer.json" if prior else "market.json")).read_text())
    path = ROOT / ("earlier.npz" if prior else "prices.npz")
    require(checksum(path) == ref["file" if prior else "prices"], "transfer file drift")
    with np.load(path) as f:
        lookup = {k: i for i, k in enumerate(f["ticker"])}
        ix = np.array([lookup[k] for k in d["ticker"]])
        require(np.array_equal(f["midpoint"][ix], d["midpoint"]), "price mismatch")
        for k in MODELS:
            d[k] = f[k][ix]
            d["sports_" + k] = f["sports_" + k][ix]
    for k, u, j in SETTINGS:
        paid, matched = net(d, k, u, j)
        old = ref["execution"][k][f"{u}/{DELAYS[j]}"]
        require(
            matched.sum() == old["matched"] and abs(paid.sum() - old["net"]) < 1e-9, "net drift"
        )
    good = np.isfinite(d["y"])
    for k in MODELS:
        expected = (ref["scores"]["corrected"] if prior else ref["scores"]["corrected"]["all"])[
            "brier"
        ][k]
        require(abs(((d[k][good] - d["y"][good]) ** 2).mean() - expected) < 1e-12, "score drift")


def metrics(d):
    y = d["y"]
    good = np.isfinite(y)
    yield good.astype(float)
    for name, ref in PAIRS:
        yield np.where(good, (d[name] - y) ** 2 - (d[ref] - y) ** 2, 0.0)
    for k, u, j in SETTINGS:
        yield net(d, k, u, j)[0]


def limits(draws, count):
    tail = 0.025 / count
    return dict(
        interval=np.quantile(draws, [0.025, 0.975]).tolist(),
        simultaneous=np.quantile(draws, [tail, 1 - tail]).tolist(),
    )


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    a, b = archives()
    align(a, True)
    align(b, False)
    joint = {
        k: np.concatenate((a[k], b[k]))
        for k in ("y", "midpoint", "W4_lag", *MODELS, *("sports_" + k for k in MODELS))
    }
    good = np.isfinite(joint["y"])
    output = dict(
        n=len(good),
        graded=int(good.sum()),
        brier={
            k: float(((v[good] - joint["y"][good]) ** 2).mean())
            for k, v in joint.items()
            if k != "y"
        },
    )
    totals = np.array(
        [sum(v.sum() for v in pair) for pair in zip(metrics(a), metrics(b), strict=True)]
    )
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, metrics)
        scores = {}
        returns = {}
        for i, (key, ref) in enumerate(PAIRS, 1):
            scores[key + "_vs_" + ref] = dict(
                delta=totals[i] / totals[0], **limits(draws[:, i] / draws[:, 0], len(PAIRS))
            )
        for i, (key, unit, j) in enumerate(SETTINGS, len(PAIRS) + 1):
            returns[f"{key}/{unit}/{DELAYS[j]}"] = dict(
                net=totals[i], **limits(draws[:, i], len(SETTINGS))
            )
        output[group] = dict(n=n, scores=scores, execution=returns)
        print(group, n, scores["full_vs_midpoint"], scores["full_vs_W12"])
    save("pooled", output)


if __name__ == "__main__":
    run()
