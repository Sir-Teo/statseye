"""W541–546. Isolated noncommercial historical replication. See replication.md."""

import sys

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conversion.fit import predict
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye_lab.efficiency import WorkloadAdjustment

from .four import NAMES, PAIRS, trial
from .history import DAY, PLAN, TOURS, VALIDATION, load
from .source import HERE, ROOT


def upstream(raw, size, lag):
    fit = predict(raw, size, lag)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    week = monday(d["cut"])
    ready = d["ready"] + lag
    x, y, p = fit["a"], fit["b"], fit["primary"]
    out = np.empty_like(x)
    for t in np.unique(week):
        past = ready <= t
        current = week == t
        model = WorkloadAdjustment.fit(x[past], y[past], p[past], d["a"][past], d["b"][past])
        out[current] = model.rates(x[current], y[current], p[current])
    return dict(fit, curve=out)


def run(tour):
    raw, size, info = load(tour)
    print(tour, info["warm"], info["test"], flush=True)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    for k in ("event", "cut", "ready", "year"):
        np.testing.assert_array_equal(d[k][::2], d[k][1::2])
    frame = {k: d[k][::2] for k in ("event", "cut", "ready", "year")}
    frame.update(a=d["a"].reshape(-1, 2), b=d["b"].reshape(-1, 2))
    week = monday(d["cut"])
    pivot = np.median(week)
    frame["first"] = week[::2] <= pivot
    pending = raw["ready"] > pivot
    require((pending & (raw["cut"] <= pivot)).any(), "empty audit")
    original = upstream(raw, size, 0)
    print(tour, "normal", flush=True)
    altered = upstream(
        dict(raw, a=np.where(pending, 2, raw["a"]), b=np.where(pending, 1, raw["b"])), size, 0
    )
    changed = {}
    for k, v in original.items():
        np.testing.assert_array_equal(v[week <= pivot], altered[k][week <= pivot])
        changed[k] = int((v != altered[k]).reshape(len(v), -1).any(1).sum())
        require(changed[k] > 0, "inactive perturbation")
    del altered
    print(tour, "perturbation", changed, flush=True)
    delayed = upstream(raw, size, 2 * DAY)
    f = {
        prefix + k: fit[k].reshape(-1, 2, size)
        for prefix, fit in (("", original), ("lag_", delayed))
        for k in ("a", "curve")
    }
    normal, w = trial(frame, f, 0)
    late, _ = trial(frame, f, 2 * DAY)
    tests = compare(frame, np.ones(len(w), bool), dict(normal=normal, delay=late), PAIRS, 10)
    for k, ref in PAIRS:
        r = tests[k + "_vs_" + ref]
        diff = normal[k] - normal[ref]
        r["seasons"] = {str(y): float(diff[frame["year"] == y].mean()) for y in range(2018, 2025)}
        r["passed"] = bool(r["passed"] and max(r["seasons"].values()) < 0)
    print(tour, [k for k, r in tests.items() if r["passed"]], flush=True)
    return dict(
        data=info,
        changed=changed,
        tests=tests,
        means={k: float(v.mean()) for k, v in normal.items()},
        mean_weights=dict(zip(NAMES, w.mean(0).tolist(), strict=True)),
    )


if __name__ == "__main__":
    tour = sys.argv[1]
    require(tour in TOURS, "unknown tour")
    write(
        ROOT / (tour + ".json"),
        dict(
            plan=PLAN,
            validation=VALIDATION,
            source=checksum(HERE / "history.json"),
            name=tour,
            report=run(tour),
        ),
    )
