"""Freeze the W24 smoother and W103 regressions after released archive feedback."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, inputs, mass
from research.combinations.source import write
from research.flow.features import mid
from research.liquidity.hurdle import forecasts
from research.signals.transfer import design, load
from research.universal.tails import FLOOR, GRID, adapt, components
from statseye.core import instant
from statseye.residual import residual_replay

HERE = Path(__file__).parent
ROOT = Path(".data/price_trial")
FILE = HERE / "export.json"
FREEZE = instant("2026-12-14T00:00:00Z").timestamp()


def smooth(raw, w):
    w = np.asarray(w)
    return (1 - FLOOR) * sum(
        v * w[..., j, None] for j, v in enumerate(components(raw))
    ) + FLOOR / raw.shape[1]


def weights():
    src = HERE.parent / "matchups/replay.json"
    ref = json.loads(src.read_text())
    d, pin = inputs()
    cut = d["cut"]
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    require(max(d["ready"]) <= FREEZE, "unreleased archive")
    result = {}
    for j, k in enumerate(STATS):
        path = CACHE.parent / "matchups" / (k + ".npz")
        require(checksum(path) == ref["mass"][k], "W19 drift")
        with np.load(path) as data:
            p = data["full"]
        y = d["y"][:, j + 1].astype(int)
        observed = np.column_stack([v[np.arange(len(p)), y] for v in components(p)])
        loss = -np.log((1 - FLOOR) * (observed @ GRID.T) + FLOOR / p.shape[1])
        w = adapt(np.r_[cut, FREEZE], np.r_[ready, np.inf], np.vstack((loss, np.zeros(len(GRID)))))
        np.testing.assert_allclose(smooth(p, w[:-1]), mass(CACHE, pin, k), atol=1e-12, rtol=0)
        result[k] = w[-1].tolist()
    return result, int(max(d["ready"]))


def coefficients():
    d = load()
    x = design(d)
    y = mid(d["future"][:, 4])
    target = forecasts(d)
    release = d["cut"] + 360
    require(release.max() <= FREEZE, "unreleased movement")
    beta = {}
    for k in ("price", "sports"):
        z = x[k]
        pred = np.full(len(y) + 1, np.nan)
        for b in residual_replay(
            np.vstack((z, np.zeros(z.shape[1]))),
            np.r_[d["cut"], FREEZE],
            np.r_[np.where(np.isfinite(y), release, np.inf), np.inf],
            np.r_[d["midpoint"], 0.5],
            np.r_[y, np.nan],
            max_change=0.08,
            bounds=(0, 1),
        ):
            pred[b.indices] = b.forecast
        np.testing.assert_allclose(pred[:-1], target[k], atol=1e-12, rtol=0)
        require(
            b.indices.tolist() == [len(y)] and b.released == np.isfinite(y).sum(), "wrong fit clock"
        )
        beta[k] = b.coefficients.tolist()
    return beta, int(release.max()), int(np.isfinite(y).sum())


def sources():
    return {
        s: checksum(HERE.parent / s)
        for s in (
            "universal/tails.json",
            "matchups/replay.json",
            "signals/transfer.json",
            "price_trial/pilot.md",
        )
    }


def run():
    w, a = weights()
    coef, b, n = coefficients()
    ROOT.mkdir(exist_ok=True, parents=True)
    write(
        ROOT / "export.json",
        dict(weights=w, beta=coef, freeze=FREEZE, latest=max(a, b), n=n, sources=sources()),
    )
    print(n, a, b)


if __name__ == "__main__":
    run()
