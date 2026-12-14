"""Nested team and league controls plus diagnostics over unpriced thresholds."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments, weekly
from research.dispersion.forecasts import cumulative
from research.frontier.counts import STATS5
from research.redistribution.score import comparison

from .replay import features
from .state import HERE, ROOT, save


def controls(d, j):
    base = features(d, j, "main")
    x = np.column_stack(
        (np.sqrt(d["centers"][:, j] + 1) - np.sqrt(1 + [11, 4, 2.5, 1.3, 17.5][j]), d["style"])
    )
    a, b = np.triu_indices(x.shape[1])
    role = np.column_stack((x, x[:, a] * x[:, b]))
    league = d["league"][:, j]
    hist = d["main"][:, 1, j]
    all_x = np.column_stack((base, role, league - hist, league))
    cols = dict(
        full=np.arange(34),
        roles=np.r_[0, 34:54],
        combined=np.arange(54),
        pooled=np.r_[0:30, 54:56, 32:34],
        league=np.r_[0, 56:58],
    )
    return all_x, {k: (v, (0,)) for k, v in cols.items()}


def run():
    pin = json.loads((HERE / "league.json").read_text())
    ref = json.loads((HERE / "state.json").read_text())
    replay = json.loads((HERE / "replay.json").read_text())
    require(
        pin["control"] == checksum(HERE / "control.md")
        and pin["file"] == checksum(ROOT / "league.npz")
        and checksum(HERE / "state.json") == pin["state"] == replay["state"]
        and ref["file"] == checksum(ROOT / "state.npz"),
        "control drift",
    )
    d = dict(np.load(ROOT / "state.npz"))
    d.update(dict(np.load(ROOT / "league.npz")))
    scores = dict(W17=d["scores"])
    main = (d["y"][:, 0] > 0) & np.isin(d["year"], [2025, 2026])
    use = (d["y"][:, 0] > 0) & (d["year"] >= 2025)
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    minutes = d["minutes"]
    central = {}
    for j, stat in enumerate(STATS5):
        path = ROOT / (stat + "-base.npy")
        require(checksum(path) == ref["bases"][stat], "base mismatch")
        f = cumulative(np.load(path))
        y = d["y"][:, j + 1]
        g, h = moments(f, y)
        x, spec = controls(d, j)
        params, _ = weekly(d["cut"], ready, x, g, h, spec)
        for k, v in params.items():
            mass = apply(f[use], v[use])
            scores.setdefault(k, np.full_like(scores["W17"], np.nan))[use, j] = rps(mass, y[use])
            if k == "full":
                require(
                    abs(scores[k][main, j].mean() - replay["reports"]["primary"]["scores"][k][j])
                    < 1e-10,
                    "W19 mismatch",
                )
                a = f[main]
                b = cumulative(mass[main[use]])
                mask = (a >= 0.25) & (a <= 0.75)
                target = y[main, None] <= np.arange(a.shape[1])
                central[stat] = dict(
                    n=int(mask.sum()),
                    W17=float(np.square(a - target)[mask].mean()),
                    W19=float(np.square(b - target)[mask].mean()),
                )
        print(stat, central[stat], flush=True)
    reports = {}
    for k, m in dict(
        primary=main,
        prior=use & (d["year"] == 2025),
        later=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
        bench=main & (minutes < 15),
        middle=main & (minutes >= 15) & (minutes < 30),
        heavy=main & (minutes >= 30),
    ).items():
        reports[k] = dict(
            n=int(m.sum()),
            **{key: comparison(d, scores, m, key, True) for key in ("W17", "full", "roles")},
        )
        print(k, {key: round(v["delta"] * 100, 5) for key, v in reports[k]["W17"]["pairs"].items()})
    save(
        "isolation",
        dict(
            replay=checksum(HERE / "replay.json"),
            league=checksum(HERE / "league.json"),
            central=central,
            reports=reports,
        ),
    )


if __name__ == "__main__":
    run()
