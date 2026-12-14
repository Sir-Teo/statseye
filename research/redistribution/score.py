"""Paired conditional count distributions and zero-inclusive opportunity errors."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.arena.players import rps
from research.frontier.counts import STATS5, context, threshold
from research.participation.data import NBA
from research.walkforward.longrun import sample

from .features import HERE, P4, ROOT, TARGETS, W4, save
from .fit import validate


def load():
    pin = validate()
    fit = json.loads((HERE / "fit.json").read_text())
    require(
        checksum(ROOT / "means.npz") == fit["means"]
        and pin["file"] == fit["panel"]
        and checksum(P4 / "means.npz") == pin["W4"],
        "fit drift",
    )
    with np.load(ROOT / "panel.npz") as f:
        d = {
            k: f[k]
            for k in (
                "index",
                "year",
                "event",
                "pid",
                "cut",
                "ready",
                "y",
                "play",
                "changed",
                "lost",
                "returned",
                "large",
            )
        }
    return d, dict(np.load(ROOT / "means.npz"))


def combine(d, means):
    a = sample()
    with np.load(NBA / "older.npz") as f:
        ix = d["index"] + len(f["pg"])
    g = a["pg"][ix]
    with np.load(P4 / "means.npz") as f:
        base = f["stack"]
    require(
        np.array_equal(a["pids"][ix], d["pid"])
        and np.array_equal(a["event"][g], d["event"])
        and np.array_equal(a["cut"][g], d["cut"])
        and np.array_equal(a["ready"][g], d["ready"])
        and np.array_equal(base[ix], means["W4"][:, :6]),
        "calendar alignment",
    )
    forecasts = {}
    for k, v in means.items():
        forecasts[k] = base.copy()
        forecasts[k][ix] = v[:, :6]
    return a, ix, forecasts


def distributions(d, means):
    a, ix, forecasts = combine(d, means)
    g = a["pg"]
    year, cut, ready = a["year"][g], a["cut"][g], a["ready"][g]
    y, x = a["py"], a["px"]
    scores = {k: np.full((len(ix), 5), np.nan) for k in means}
    pin = json.loads((W4 / "scores.json").read_text())["results"]
    for season in (2025, 2026, 2027):
        m = (d["year"] == season) & (d["y"][:, 0] > 0)
        test = ix[m]
        train = (year >= 2018) & (year < season) & (y[:, 0] > 0) & (ready <= cut[test].min())
        require(
            cut[train].max() < cut[test].min() and ready[train].max() < cut[test].min(),
            "leaking calibration",
        )
        for j, stat in enumerate(STATS5, 1):
            ctx = context(x[train], stat), context(x[test], stat)
            for k, v in forecasts.items():
                pmf = threshold(v[train, j], v[test, j], y[train, j], ctx)
                scores[k][m, j - 1] = rps(pmf, y[test, j])
        prev = pin[str(season)]
        expected = (np.array(prev["by_stat"]["stack"]) + 1) * prev["W2"]
        require(
            prev["n"] == len(test)
            and np.allclose(expected, scores["W4"][m].mean(0), atol=1e-10, rtol=0),
            "W4 parity failure",
        )
        print(season, len(test), flush=True)
    return scores


def comparison(d, values, m, ref, relative=False):
    return intervals(
        d["year"][m],
        d["cut"][m],
        values[ref][m],
        {k: v[m] for k, v in values.items() if k != ref},
        relative=relative,
    )


def estimates(d, means, m, cols, unconditional):
    y = d["y"][m][:, cols]
    weights = d["play"][m, None] if unconditional else 1.0
    errors = {k: v[m][:, cols] * weights - y for k, v in means.items()}
    out = dict(
        n=int(m.sum()), games=len(set(d["event"][m])), observed=y.mean(0).tolist(), scores={}
    )
    for k, e in errors.items():
        out["scores"][k] = dict(
            mae=np.abs(e).mean(0).tolist(),
            rmse=np.sqrt((e**2).mean(0)).tolist(),
            bias=e.mean(0).tolist(),
        )
    for ref in ("W4", "player"):
        results = {}
        for j, col in enumerate(cols):
            if col not in (0, 1, 6, 7, 8):
                continue
            values = {k: np.abs(v[:, j]) for k, v in errors.items()}
            results[TARGETS[col]] = intervals(d["year"][m], d["cut"][m], values.pop(ref), values)[
                "pairs"
            ]
        out["mae_vs_" + ref] = results
    return out


def score(d, means, values):
    main = (d["year"] >= 2025) & (d["year"] <= 2026)
    groups = dict(
        primary=main,
        prior=d["year"] == 2025,
        later=d["year"] == 2026,
        partial=d["year"] == 2027,
        large=main & d["large"],
        changed=main & d["changed"],
        lost=main & d["lost"],
        returned=main & d["returned"],
        partial_changed=(d["year"] == 2027) & d["changed"],
    )
    results = {}
    for name, m in groups.items():
        good = m & (d["y"][:, 0] > 0)
        require(
            good.any() and all(np.isfinite(v[good]).all() for v in values.values()),
            "unscored population",
        )
        avg = {k: v[good].mean(0) for k, v in values.items()}
        tests = {
            ref: comparison(d, values, good, ref, True) for ref in ("W4", "player", "team", "rule")
        }
        results[name] = dict(
            conditional=estimates(d, means, good, list(range(len(TARGETS))), False),
            unconditional=estimates(d, means, m, [0, 6, 7, 8], True),
            rps={k: v.tolist() for k, v in avg.items()},
            relative={k: (v / avg["W4"] - 1).tolist() for k, v in avg.items()},
            tests=tests,
        )
        print(
            name,
            int(good.sum()),
            {k: round(v["delta"] * 100, 4) for k, v in tests["W4"]["pairs"].items()},
        )
    gate = {}
    for k, v in results["primary"]["tests"]["W4"]["pairs"].items():
        gate[k] = (
            v["delta"] <= -0.001
            and v["simultaneous"][1] < 0
            and all(results[s]["tests"]["W4"]["pairs"][k]["delta"] < 0 for s in ("prior", "later"))
            and results["partial"]["tests"]["W4"]["pairs"][k]["delta"] <= 0.001
        )
    return dict(
        results=results,
        gate=gate,
        targets=TARGETS,
        unconditional_targets=["min", "fga", "opportunities", "share"],
        stats=STATS5,
    )


def run():
    d, means = load()
    scores = distributions(d, means)
    np.savez(ROOT / "rps.npz", **scores)
    result = score(d, means, scores)
    save(
        "scores",
        dict(**result, file=checksum(ROOT / "rps.npz"), means=checksum(ROOT / "means.npz")),
    )
    print("screen", result["gate"])


if __name__ == "__main__":
    run()
