"""Walk-forward attribution for neighboring spread prices."""

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS
from research.walkforward.clock import Ridge, monday

from .evaluate import compare, signals, simulate
from .ladder import conflicts, load, snapshot, task
from .meta import HERE, save


def forecast(q):
    week = monday(q["time"])
    eligible = week >= q["first"] + 14 * 86400
    p = q["base"]
    y = q["future"][:, 0] - p
    pred = dict(carry=p.copy(), fixed=np.clip(p + 0.1 * q["interp"], 0, 1))
    audit = {}
    for name in ("own", "linked"):
        x = q[name]
        pred[name] = np.full_like(p, np.nan)
        model = Ridge(x.shape[1], 1, lam=500)
        trained = np.zeros(len(x), bool)
        for t in np.unique(week[eligible]):
            test = week == t
            fit = (q["release"] <= t) & np.isfinite(y)
            require(
                fit.any() and not np.intersect1d(q["game"][fit], q["game"][test]).size, "overlap"
            )
            ix = fit & ~trained
            model.add(x[ix], y[ix, None])
            trained = fit
            pred[name][test] = np.clip(
                p[test] + np.clip(model.predict(x[test])[:, 0], -0.05, 0.05), 0, 1
            )
            audit[str(t)] = dict(
                training=model.n,
                release=int(q["release"][fit].max()),
                start=int(q["time"][test].min()),
            )
    for v in pred.values():
        require(np.isfinite(v[eligible]).all(), "invalid predictions")
        v[~eligible] = np.nan
    return eligible, pred, audit


def analyze(q, test, p):
    masks = dict(
        all=test,
        tight=test & q["tight"],
        exact=test & q["exact"],
        tight_exact=test & q["tight"] & q["exact"],
    )
    report = {k: compare(q, 0, p, mask) for k, mask in masks.items()}
    valid = test & np.isfinite(q["future"][:, 0])
    _, g = np.unique(q["date"][valid], return_inverse=True)
    n = np.bincount(g)
    y = q["future"][valid, 0]
    for k in ("carry", "own"):
        diff = 10000 * ((p["linked"][valid] - y) ** 2 - (p[k][valid] - y) ** 2)
        report["all"][k]["worst_omit_date"] = float(
            np.max((diff.sum() - np.bincount(g, weights=diff)) / (len(y) - n))
        )
    # A sensitivity scenario only. Never create a fill from a missing bar.
    unchanged = np.where(valid, q["future"][:, 0], q["base"])
    report["unchanged_if_missing"] = {
        k: float(np.mean(((v[test] - unchanged[test]) * 100) ** 2)) for k, v in p.items()
    }
    return report


def run(delay):
    d = load()
    s = snapshot(d, delay)
    result = dict(conflicts=conflicts(d, s))
    pivot = int(np.median(s["time"][monday(s["time"]) >= d["cut"].min() + 1800 + 14 * 86400]))
    after = d["cut"][:, None] + OFFSETS * 60 > pivot - delay * 60
    alt = dict(d)
    for key in ("winner", "spread"):
        bars = d[key].copy()
        bars[np.isfinite(bars[..., 0]) & after[:, None, :], :2] = [0.64, 0.37]
        alt[key] = bars
    stress = snapshot(alt, delay)
    for name in ("winner", "spread"):
        winner = name == "winner"
        q, raw = task(d, s, winner)
        test, p, audit = forecast(q)
        a, _ = task(alt, stress, winner)
        other = forecast(a)[1]
        before = test & (q["time"] <= pivot)
        require(
            np.array_equal(q["time"], a["time"])
            and np.array_equal(q["linked"][before], a["linked"][before])
            and all(np.array_equal(v[before], other[k][before]) for k, v in p.items()),
            "future information",
        )
        changed = int((abs(p["linked"] - other["linked"]) > 1e-9).sum())
        require(changed > 0 and before.any(), "weak perturbation")
        row = analyze(q, test, p)
        orders, best = signals(q, 0, p["linked"])
        row["training"] = audit
        row["control"] = dict(
            prior=int(before.sum()),
            pending=int((before & (q["time"] + 300 > pivot - 60 * delay)).sum()),
            changed=changed,
        )
        row["execution"] = dict(
            best=best,
            scenarios={
                f"lag{lag}_volume{int(v)}": simulate(raw, q, 0, orders, lag, v)
                for lag in (1, 3)
                for v in (False, True)
            },
        )
        result[name] = row
        print(
            delay,
            name,
            row["all"]["n"],
            row["all"]["mse"],
            row["all"]["own"]["bounds"],
            len(orders),
            flush=True,
        )
        del q, raw, a
    return result


if __name__ == "__main__":
    results = {str(delay): run(delay) for delay in (0, 1)}
    gate = {
        name: all(
            r[name]["all"][ref]["bounds"][1] < 0
            for r in results.values()
            for ref in ("carry", "own")
        )
        for name in ("winner", "spread")
    }
    save("curve", dict(collection=checksum(HERE / "collection.json"), results=results, gate=gate))
