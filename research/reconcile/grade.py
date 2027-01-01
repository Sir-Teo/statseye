"""W445–451. Evaluate immutable two-count tables and past-only weight updates."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.conversion import data, grade
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye_lab.efficiency import workload_joint
from statseye_lab.reconcile import anchor_success, feasible_success, reconcile_counts

from .source import HERE, PANELS, ROOT, load

PAIRS = [
    ("joint", "workload"),
    ("joint", "weighted"),
    ("success", "workload"),
    ("descending", "workload"),
    ("mix", "workload"),
]
SINGLE = [("mix", "direct"), ("mix", "workload")]


def weight(base, alternative):
    """Minimum of the strictly convex released mixture loss on [0,1]."""
    diff = alternative - base

    def slope(w):
        return 20 * w - (diff / ((1 - w) * base + w * alternative)).sum()

    if slope(0) >= 0:
        return 0.0
    if slope(1) <= 0:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(48):
        mid = (hi + lo) * 0.5
        if slope(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) * 0.5


def blend(base, alternative, week, ready):
    require(
        (ready > week).all() and (base > 0).all() and (alternative > 0).all(), "invalid release"
    )
    out = np.empty(len(week))
    for t in np.unique(week):
        fit = ready <= t
        out[week == t] = weight(base[fit], alternative[fit])
    return out


def tables(x, y, curve):
    p = workload_joint(x, curve)
    yield "workload", p
    yield "weighted", grade.balanced(x, y, weighted=True)
    yield "success", anchor_success(p, y)
    yield "descending", reconcile_counts(p, y, passes=0)
    yield "joint", reconcile_counts(p, y)


def run(d, f, lag):
    key = "lag_" if lag else ""
    x, y, curve = (f[key + k] for k in ("a", "b", "curve"))
    a, b = d["a"], d["b"]
    scores = defaultdict(list)
    attempts = defaultdict(list)
    made = defaultdict(list)
    goal = feasible_success(x, y)
    change = 0.5 * abs(goal - y).sum(1)
    checks = dict(opportunities=0.0, successes=0.0, sum=0.0)
    for start in range(0, len(a), 256):
        ix = slice(start, start + 256)
        n = len(a[ix])
        for k, p in tables(x[ix], y[ix], curve[ix]):
            require((p >= 0).all() and not np.triu(p, 1).any(), "illegal mass")
            q, r = p.sum(2), p.sum(1)
            checks["sum"] = max(checks["sum"], abs(r.sum(1) - 1).max())
            if k != "success":
                checks["opportunities"] = max(checks["opportunities"], abs(q - x[ix]).max())
            if k != "workload":
                target = y[ix] if k == "success" else goal[ix]
                checks["successes"] = max(checks["successes"], abs(r - target).max())
            scores[k].append(p[np.arange(n), a[ix], b[ix]])
            attempts[k].append(q)
            made[k].append(r)
    require(max(checks.values()) < 1e-10, "incorrect marginal")
    masses = {k: np.concatenate(v) for k, v in scores.items()}
    week = monday(d["cut"])
    ready = d["ready"] + lag
    m = blend(masses["workload"], masses["joint"], week, ready)
    if not lag:
        t = week[d["first"]].max()
        other = blend(masses["workload"], np.where(ready > t, 1, masses["joint"]), week, ready)
        np.testing.assert_array_equal(m[week <= t], other[week <= t])
        require((m[week > t] != other[week > t]).any(), "inactive mutation")
    masses["mix"] = masses["workload"] * (1 - m) + masses["joint"] * m
    require(all((v > 0).all() for v in masses.values()), "zero likelihood")

    def rps(group, direct, actual):
        probs = {k: np.vstack(v) for k, v in group.items()}
        probs["mix"] = probs["workload"] * (1 - m[:, None]) + probs["joint"] * m[:, None]
        probs["direct"] = direct
        return {k: score(v, actual)["rps"] for k, v in probs.items()}

    stats = dict(
        joint={k: -np.log(v) for k, v in masses.items()},
        attempts=rps(attempts, x, a),
        made=rps(made, y, b),
    )
    return stats, dict(
        max_error=checks,
        mean_weight=m.mean(),
        final_weight=m[week.argmax()],
        modified=int((change > 1e-10).sum()),
        mean_shift=change.mean(),
        largest=change.max(),
    )


def report(name):
    d, f, ref = load(name)
    normal, info = run(d, f, 0)
    delay, lagged = run(d, f, 172800)
    old = json.loads((data.HERE / "controls.json").read_text())["panels"][name]["joint"]["means"]
    means = {s: {k: v.mean() for k, v in group.items()} for s, group in normal.items()}
    for k, val in (("workload", ref["joint"]["workload"]), ("weighted", old["weighted"])):
        np.testing.assert_allclose(means["joint"][k], val, rtol=0, atol=1e-12)
    tests = {}
    for key, pairs in (("joint", PAIRS), ("made", SINGLE)):
        tests[key] = compare(
            d,
            np.ones(len(d["a"]), bool),
            dict(normal=normal[key], delay=delay[key]),
            pairs,
            len(pairs) * len(PANELS),
        )
    print(
        name,
        {k: round(float(v), 6) for k, v in means["joint"].items()},
        round(float(info["mean_weight"]), 4),
        [k for k, v in tests["joint"].items() if v["passed"]],
        flush=True,
    )
    return dict(n=len(d["a"]), means=means, checks=info, delay=lagged, tests=tests)


if __name__ == "__main__":
    write(
        ROOT / "grade.json",
        dict(source=checksum(HERE / "source.json"), results={k: report(k) for k in PANELS}),
    )
