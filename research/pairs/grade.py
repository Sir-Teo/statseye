"""W488–495. Refit signed dispersion from prior releases at each weekly cutoff."""

from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.reconcile.grade import weight
from research.reconcile.source import HERE as INPUT
from research.reconcile.source import PANELS, load
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye_lab.efficiency import workload_joint
from statseye_lab.pairs import paired_joint

HERE = Path(__file__).parent
ROOT = Path(".data/pairs")
PLAN = "d7b0bd3376066b4166b8a4d6fec58ebf17e16873344ee9f2cfc74dfe289e94ed"
DIRECTIONS = ("narrow", "wide")


def fit(mass, week, ready):
    require((ready > week).all() and all((v > 0).all() for v in mass.values()), "invalid fit")
    w = {k: np.zeros(len(week)) for k in DIRECTIONS}
    adaptive = np.zeros(len(week))
    for t in np.unique(week):
        past = ready <= t
        current = week == t
        base = mass["workload"][past]
        best = 0
        for k, sign in zip(DIRECTIONS, (-1, 1), strict=True):
            candidate = mass[k][past]
            alpha = weight(base, candidate)
            w[k][current] = alpha
            gain = np.log(((1 - alpha) * base + alpha * candidate) / base).sum() - 10 * alpha**2
            if gain > best:
                adaptive[current] = sign * alpha
                best = gain
    return dict(w, adaptive=adaptive)


def distributions(x, curve):
    yield "workload", workload_joint(x, curve)
    for key, value in zip(DIRECTIONS, (-0.75, 0.75), strict=True):
        yield key, paired_joint(x, curve, value)


def mix(raw, w):
    alpha = w["adaptive"]
    base = raw["workload"]
    if base.ndim == 2:
        alpha = alpha[:, None]
    out = base * (1 - abs(alpha))
    out += raw["narrow"] * np.maximum(-alpha, 0)
    out += raw["wide"] * np.maximum(alpha, 0)
    return out


def trial(d, f, lag):
    prefix = "lag_" if lag else ""
    x, direct, curve = (f[prefix + k] for k in ("a", "b", "curve"))
    a, b = d["a"], d["b"]
    grid = np.arange(x.shape[1])
    mass = {k: np.empty(len(a)) for k in ("workload", *DIRECTIONS)}
    marginal = {k: np.empty_like(x) for k in mass}
    error = 0.0
    for pos in range(0, len(a), 512):
        ix = slice(pos, pos + 512)
        for k, p in distributions(x[ix], curve[ix]):
            require((p >= 0).all() and not np.triu(p, 1).any(), "invalid count")
            error = max(
                error, abs(p.sum(2) - x[ix]).max(), abs(p @ grid - x[ix] * curve[ix] * grid).max()
            )
            mass[k][ix] = p[np.arange(len(a[ix])), a[ix], b[ix]]
            marginal[k][ix] = p.sum(1)
    require(error < 1e-10, "mean or mass changed")
    week = monday(d["cut"])
    ready = d["ready"] + lag
    w = fit(mass, week, ready)
    boundary = week[d["first"]].max()
    perturbed = {
        k: np.where(ready > boundary, 0.25 if k == "wide" else 0.01, v) for k, v in mass.items()
    }
    other = fit(perturbed, week, ready)
    for k in w:
        np.testing.assert_array_equal(w[k][week <= boundary], other[k][week <= boundary])
    require((w["adaptive"] != other["adaptive"]).any(), "ineffective perturbation")
    joint = {k: -np.log((1 - w[k]) * mass["workload"] + w[k] * mass[k]) for k in DIRECTIONS}
    joint["adaptive"] = -np.log(mix(mass, w))
    joint["workload"] = -np.log(mass["workload"])
    preds = dict(workload=marginal["workload"], direct=direct, adaptive=mix(marginal, w))
    made = {k: score(v, b)["rps"] for k, v in preds.items()}
    return dict(joint=joint, made=made), dict(
        max_error=error,
        mean_signed=w["adaptive"].mean(),
        narrow=int((w["adaptive"] < 0).sum()),
        wide=int((w["adaptive"] > 0).sum()),
        final_signed=w["adaptive"][week.argmax()],
    )


def report(name):
    d, f, ref = load(name)
    normal, info = trial(d, f, 0)
    delay, late = trial(d, f, 172800)
    means = {k: {j: v.mean() for j, v in values.items()} for k, values in normal.items()}
    np.testing.assert_allclose(
        means["joint"]["workload"], ref["joint"]["workload"], atol=1e-12, rtol=0
    )
    tests = {}
    for k, pairs in (
        ("joint", [(j, "workload") for j in (*DIRECTIONS, "adaptive")]),
        ("made", [("adaptive", j) for j in ("workload", "direct")]),
    ):
        tests[k] = compare(
            d, np.ones(len(d["a"]), bool), dict(normal=normal[k], delay=delay[k]), pairs, 30
        )
    print(name, means["joint"], [k for k, v in tests["joint"].items() if v["passed"]], flush=True)
    return dict(n=len(d["a"]), means=means, checks=info, delay=late, tests=tests)


if __name__ == "__main__":
    require(checksum(HERE / "plan.md") == PLAN, "plan drift")
    ROOT.mkdir(exist_ok=True, parents=True)
    write(
        ROOT / "grade.json",
        dict(
            plan=PLAN,
            source=checksum(INPUT / "source.json"),
            results={k: report(k) for k in PANELS},
        ),
    )
