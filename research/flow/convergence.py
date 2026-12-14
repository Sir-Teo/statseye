"""Attribute errors for two related contracts to shared movement and convergence."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.walkforward.clock import monday

from .archive import HERE, ROOT
from .features import sample
from .score import subsets


def parts(pair):
    return np.stack(((pair[..., 0] + pair[..., 1]) / 2, (pair[..., 0] - pair[..., 1]) / 2), axis=-1)


def persistence(d, warmup=100):
    x = d["gap"] / 2
    y = parts(d["future"])[:, 1]
    week = monday(d["time"])
    rho = np.full(len(week), np.nan)
    for t in np.unique(week):
        keep = (d["release"] <= t) & np.isfinite(y)
        if len(np.unique(d["game"][keep])) < warmup:
            continue
        coef = (x[keep] @ y[keep]) / max(x[keep] @ x[keep], 1e-12)
        rho[week == t] = np.clip(coef, 0.0, 1.0)
    return rho


def compare(d, forecasts, rho, mask):
    take = mask & np.isfinite(d["future"]).all(1)
    stamp = d["release"][take] - 45000
    year = d["season"][take]
    true = d["future"][take, :2]
    prices = d["m"][take]
    fitted = parts(prices)
    fitted[:, 1] *= rho[take]
    models = {k: v[take, :2] for k, v in forecasts.items()}
    models["ar"] = 2 * parts(fitted)
    models["carry"] = prices
    week = monday(stamp + 1800)
    _, group = np.unique(week, return_inverse=True)

    def errors(p):
        err = (parts(p) - parts(true)) ** 2
        total = ((p - true) ** 2).mean(axis=1)
        require(
            np.allclose(total, err.sum(axis=1), atol=1e-14, rtol=0), "inconsistent decomposition"
        )
        return np.column_stack((err, total)) * 10000

    loss = {k: errors(v) for k, v in models.items()}
    base = loss["carry"]
    results = {}
    for k, v in loss.items():
        diff = (base - v).mean(axis=0)
        results[k] = dict(
            mse=v.mean(axis=0).tolist(),
            gain=diff.tolist(),
            weeks_better=int(np.sum(np.bincount(group, weights=base[:, 2] - v[:, 2]) > 1e-12)),
        )
    tests = {}
    for j, name in enumerate(("common", "gap", "total")):
        tests[name] = intervals(
            year, stamp, base[:, j], {k: v[:, j] for k, v in loss.items() if k != "carry"}
        )
    tests["vs_ar"] = intervals(
        year,
        stamp,
        loss["ar"][:, 2],
        {k: v[:, 2] for k, v in loss.items() if k not in ("carry", "ar")},
    )
    return dict(
        n=len(true),
        weeks=len(np.unique(week)),
        rho_quantiles=np.quantile(rho[take], [0, 0.5, 1]).tolist(),
        models=results,
        tests=tests,
    )


def run():
    record = dict(plan=checksum(HERE / "convergence.md"), forecasts=checksum(HERE / "results.json"))
    for delay, key in enumerate(("current", "delayed")):
        d = sample(delay)
        rho = persistence(d)
        ok = np.isfinite(rho)
        path = ROOT / (key + ".npz")
        require(
            checksum(path) == json.loads((HERE / "results.json").read_text())[key]["file"],
            "forecast mismatch",
        )
        p = dict(np.load(path))
        require(
            np.array_equal(d["event"][ok], p["event"]) and np.array_equal(d["time"][ok], p["time"]),
            "different sample",
        )
        panel = {k: v[ok] for k, v in d.items()}
        models = {
            k: v for k, v in p.items() if k in ("movement", "pressure", "interactions", "tree")
        }
        record[key] = {
            k: compare(panel, models, rho[ok], m)
            for k, m in subsets(panel, np.ones(ok.sum(), bool)).items()
        }
        print(key, record[key]["all"]["models"])
    (ROOT / "convergence.json").write_text(
        json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
