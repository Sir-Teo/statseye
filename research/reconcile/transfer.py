"""W453–455. A separate replay of shot counts outside the development leagues."""

from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.conversion.fit import predict
from research.stages.efficiency import predict as adjust
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye_lab.efficiency import workload_joint
from statseye_lab.reconcile import reconcile_counts

from .fixtures import load
from .grade import blend
from .source import HERE, ROOT

PAIRS = [("workload", "base"), ("workload", "offset"), ("mix", "workload"), ("joint", "workload")]


def observations():
    raw, divisions = load()
    d = {k: v[raw["valid"]] for k, v in raw.items()}
    names = np.column_stack((d["home"], d["away"]))
    a, b = d["shots"].reshape(-1, 2).T
    out = {k: np.repeat(d[k], 2) for k in ("event", "year", "cut", "ready", "league")}
    flags = out["league"][:, None] == np.array(divisions)
    x = np.column_stack((np.tile([1, 0], len(names)), flags))
    return dict(
        out,
        who=names.ravel(),
        opponent=names[:, ::-1].ravel(),
        a=a,
        b=b,
        x=x,
        warm=out["year"] <= 2023,
        test=out["year"] > 2023,
    )


def forecast(raw, lag):
    fit = predict(raw, 64, lag)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    x, y = fit["a"], fit["b"]
    a, b = d["a"], d["b"]
    week, ready = monday(d["cut"]), d["ready"] + lag
    curves = adjust(x, y, fit["primary"], week, ready, a, b)
    masses = defaultdict(list)
    marginals = defaultdict(list)
    for i in range(0, len(a), 256):
        ix = slice(i, i + 256)
        workload = workload_joint(x[ix], curves["workload"][ix])
        for name in ("base", "offset", "workload", "joint"):
            if name == "joint":
                p = reconcile_counts(workload, y[ix])
            elif name == "workload":
                p = workload
            else:
                p = workload_joint(x[ix], curves[name][ix])
            np.testing.assert_allclose(p.sum(2), x[ix], rtol=0, atol=1e-11)
            masses[name].append(p[np.arange(len(a[ix])), a[ix], b[ix]])
            marginals[name].append(p.sum(1))
    mass = {k: np.concatenate(v) for k, v in masses.items()}
    pmf = {k: np.vstack(v) for k, v in marginals.items()}
    w = blend(mass["workload"], mass["joint"], week, ready)
    mass["mix"] = mass["workload"] * (1 - w) + mass["joint"] * w
    pmf["mix"] = pmf["workload"] * (1 - w[:, None]) + pmf["joint"] * w[:, None]
    pmf["direct"] = y
    require(all((q > 0).all() for q in mass.values()), "zero likelihood")
    return dict(
        joint={k: -np.log(v) for k, v in mass.items()},
        made={k: score(v, b)["rps"] for k, v in pmf.items()},
        audit=dict(x=x, y=y, **curves, w=w),
    )


def windows(d):
    for name, mask in (
        ("complete", (d["year"] >= 2024) & (d["year"] <= 2026)),
        ("partial", d["year"] == 2027),
    ):
        pivot = np.median(d["cut"][mask])
        yield name, mask, dict(d, first=d["cut"] <= pivot)


def run():
    raw = observations()
    d = {k: v[raw["test"]] for k, v in raw.items()}
    normal = forecast(raw, 0)
    lagged = forecast(raw, 172800)
    weeks = monday(d["cut"])
    pivot = np.median(weeks)
    pending = raw["ready"] > pivot
    altered = forecast(
        dict(raw, a=np.where(pending, 2, raw["a"]), b=np.where(pending, 1, raw["b"])), 0
    )
    audit = dict(early=int((weeks <= pivot).sum()), changed={})
    for k, x in normal["audit"].items():
        other = altered["audit"][k]
        np.testing.assert_array_equal(x[weeks <= pivot], other[weeks <= pivot])
        changes = (x != other).reshape(len(x), -1).any(1)
        require(changes.any(), "inactive audit")
        audit["changed"][k] = int(changes.sum())

    def summary(use):
        return dict(
            n=int(use.sum()),
            games=len(set(d["event"][use])),
            **{m: {k: v[use].mean() for k, v in normal[m].items()} for m in ("joint", "made")},
        )

    out = {}
    for name, mask, frame in windows(d):
        tests = compare(
            frame, mask, dict(normal=normal["joint"], delay=lagged["joint"]), PAIRS, len(PAIRS)
        )
        out[name] = dict(
            all=summary(mask),
            tests=tests,
            divisions={
                league: summary(mask & (d["league"] == league))
                for league in np.unique(d["league"][mask])
            },
        )
        print(name, out[name]["all"], [k for k, v in tests.items() if v["passed"]], flush=True)
    write(
        ROOT / "transfer.json",
        dict(source=checksum(HERE / "fixtures.json"), audit=audit, results=out),
    )


if __name__ == "__main__":
    run()
