"""W94. Transfer the two automatic dependence models to the sampled combinations."""

import json
import os
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, inputs
from research.joint.quoted import surfaces
from statseye.dependence import intersection_bounds

from .extend import collect, selected, terms
from .grade import bounds, history
from .graph import forecast
from .source import HERE, ROOT, Cache, write


def predict(legs, tables):
    groups = defaultdict(list)
    margins = []
    for v, side in legs:
        groups[v["pid"]].append((v, side))
        p = v["prob"] if side else 1 - v["prob"]
        margins.append([p - 0.5 * v["width"], p + 0.5 * v["width"]])
    result = {
        key: intersection_bounds(margins, independent=b)
        for key, b in (("free", False), ("product", True))
    }
    scores = dict(tree=1.0, pairwise=1.0, information=1.0)
    for group in groups.values():
        group.sort(key=lambda v: STATS.index(v[0]["stat"]))
        stat = [v["stat"] for v, _ in group]
        strikes = [v["strike"] for v, _ in group]
        p = np.array([v["prob"] for v, _ in group])
        models, _ = forecast(stat, strikes, p, tables)
        state = sum(int(side) << j for j, (_, side) in enumerate(group))
        for k in scores:
            scores[k] *= float(models[k].mass[state])
    return dict(result, **scores)


def analyze(rows, primary=False):
    dates, idx = np.unique([r["date"] for r in rows], return_inverse=True)
    if not rows:
        return dict(n=0)
    y = np.array([r["paid"] for r in rows])
    price = np.array([r["trade"] for r in rows])
    names = ("base", "tree", "information", "pairwise", "trade")
    p = {k: np.array([r[k] for r in rows]) for k in names}
    losses = dict(
        mse={k: (v - y) ** 2 for k, v in p.items()}, mae={k: abs(v - price) for k, v in p.items()}
    )
    out = dict(
        n=len(y),
        dates=len(dates),
        metrics={
            k: {name: float(a.mean()) for name, a in scores.items()} for k, scores in losses.items()
        },
    )
    binary = [r for r in rows if r["status"] == "binary"]
    out["binary"] = len(binary)
    for band in ("free", "product"):
        out[band] = dict(
            above=sum(r["trade"] > r[band][1] + 1e-10 for r in binary),
            below=sum(r["trade"] < r[band][0] - 1e-10 for r in binary),
        )
    if primary and len(y) >= 100 and len(dates) >= 20:
        contrasts = {
            f"{k}/{name}-{ref}": loss[name] - loss[ref]
            for k, loss in losses.items()
            for name in ("information", "pairwise")
            for ref in ("tree", "base", "trade")
            if k == "mse" or ref != "trade"
        }
        require(len(contrasts) == 10, "contrast count")
        out["bounds"] = bounds(idx, contrasts, 10)
    return out


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    pin = json.loads((HERE / "grade.json").read_text())
    require(
        checksum(ROOT / "broad.json") == pin["reports"]["W91"]["file"]
        and checksum(HERE / "extended.json") == pin["extended"],
        "W91 drift",
    )
    obs = json.loads((ROOT / "broad.json").read_text())
    d, index, rows, _ = selected(True)
    meta = terms({k for r in rows for k, _ in r["legs"]})
    fetch = Cache()
    extra = collect(fetch, d, index, rows, meta)
    require(
        fetch.hashes == json.loads((HERE / "extended.json").read_text())["raw"],
        "later game history drift",
    )
    book = history(d, index, rows, meta, extra)
    lookup = {r["id"]: r for r in rows}
    surface = surfaces(*inputs())
    result = {}
    forecasts = {}
    for lag in (0, 1):
        scored = []
        for v in obs[str(lag)]:
            if not v["repeat"]:
                continue
            r = lookup[v["id"]]
            t = r["cut"]
            n = np.searchsorted(surface["cut"], t, side="right") - 1
            require(n >= 0 and surface["cut"][n] <= t, "future information")
            tables = {k: m[n] for k, m in surface.items() if k != "cut"}
            p = predict([(book[t, k, lag], side) for k, side in r["legs"]], tables)
            require(abs(p["tree"] - v["tree"]) < 1e-12, "W87 probability drift")
            scored.append(dict(v, **p))
        result[str(lag)] = dict(
            all=analyze(scored, lag == 0),
            december=analyze([r for r in scored if r["date"].startswith("2026-12")]),
            tight=analyze([r for r in scored if r["tight"]]),
        )
        forecasts[str(lag)] = scored
    path = ROOT / "transfer-rows.json"
    write(path, forecasts)
    write(
        ROOT / "transfer.json",
        dict(
            results=result,
            protocol=checksum(HERE / "transfer.md"),
            file=checksum(path),
            w91=checksum(HERE / "grade.json"),
            w92=checksum(HERE / "graph.json"),
        ),
    )
    print(result["0"]["all"])


if __name__ == "__main__":
    run()
