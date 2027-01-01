"""W496–504. Recalibration of the workload distribution before converting chances."""

import json
import sys

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.pairs.count_tilt import CountTilt
from research.reconcile.source import PANELS, load
from research.reconcile.transfer import observations, windows
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye.calibration import RankCalibration
from statseye_lab.efficiency import workload_joint

from .grade import HERE, INPUT, ROOT

PLAN = "cbf17439c35eb0f9231e46065382e3f0f0648e11f28e205af68c6aeef1377300"
PAIRS = dict(
    joint=[("tilt", "raw"), ("power", "raw"), ("tilt", "power"), ("tilt", "rank")],
    opportunities=[("tilt", "raw")],
    made=[("tilt", "raw"), ("tilt", "direct")],
)


def replay(p, y, week, ready, until=None):
    require((ready > week).all(), "early feedback")
    rank = RankCalibration()
    updates = dict(tilt=CountTilt(), power=CountTilt())
    out = {k: np.zeros_like(p) for k in ("rank", "tilt", "power")}
    previous = -np.inf
    for t in np.unique(week):
        if until is not None and t > until:
            break
        ix = week == t
        fit = ready <= t
        new = fit & (ready > previous)
        if new.any():
            rank.learn(p[new], y[new])
            data = p[fit]
            actual = y[fit]
            for k, model in updates.items():
                updates[k] = CountTilt.fit(data, actual, location=k == "tilt", initial=model)
        out["rank"][ix] = rank.apply(p[ix])
        for k, model in updates.items():
            out[k][ix] = model.apply(p[ix])
        previous = t
    return out


def trial(d, f, lag):
    prefix = "lag_" if lag else ""
    p, direct, curve = [f[prefix + k] for k in ("a", "b", "curve")]
    a, b = d["a"], d["b"]
    week = monday(d["cut"])
    ready = d["ready"] + lag
    forecasts = replay(p, a, week, ready)
    if not lag:
        pivot = np.unique(week)[len(np.unique(week)) // 3]
        changed = replay(
            p,
            np.where(ready > pivot, 0, a),
            week,
            ready,
            until=np.unique(week)[-1]
            if len(a) < 20000
            else np.unique(week)[len(np.unique(week)) // 3 + 8],
        )
        for key, value in forecasts.items():
            np.testing.assert_array_equal(value[week <= pivot], changed[key][week <= pivot])
            after = (week > pivot) & (changed[key].sum(1) > 0)
            require((value[after] != changed[key][after]).any(), "inactive perturbation")
    joint, attempts, made = {}, {}, dict(direct=score(direct, b)["rps"])
    for k, x in dict(raw=p, **forecasts).items():
        require(np.array_equal(x > 0, p > 0), "support drift")
        np.testing.assert_allclose(x.sum(1), 1, atol=1e-10, rtol=0)
        attempts[k] = score(x, a)["rps"]
        masses = []
        probs = []
        for start in range(0, len(a), 512):
            ix = slice(start, start + 512)
            law = workload_joint(x[ix], curve[ix])
            np.testing.assert_allclose(law.sum(2), x[ix], atol=1e-11, rtol=0)
            masses.append(law[np.arange(len(a[ix])), a[ix], b[ix]])
            probs.append(law.sum(1))
        joint[k] = -np.log(np.concatenate(masses))
        made[k] = score(np.vstack(probs), b)["rps"]
    return dict(joint=joint, opportunities=attempts, made=made)


def evaluate(d, use, normal, delay, expected):
    means = {s: {k: float(v[use].mean()) for k, v in stats.items()} for s, stats in normal.items()}
    np.testing.assert_allclose(means["joint"]["raw"], expected, atol=1e-12, rtol=0)
    tests = {
        s: compare(d, use, dict(normal=normal[s], delay=delay[s]), pairs, 56)
        for s, pairs in PAIRS.items()
    }
    print(
        int(use.sum()),
        means["joint"],
        {s: [k for k, r in stats.items() if r["passed"]] for s, stats in tests.items()},
        flush=True,
    )
    return dict(n=int(use.sum()), means=means, tests=tests)


def panel(name):
    d, f, ref = load(name)
    print(name, flush=True)
    return evaluate(
        d, np.ones(len(d["a"]), bool), trial(d, f, 0), trial(d, f, 172800), ref["joint"]["workload"]
    )


def extra():
    pin = json.loads((HERE / "extra.json").read_text())
    require(
        pin["fixtures"] == checksum(INPUT / "fixtures.json")
        and pin["file"] == checksum(ROOT / "extra.npz"),
        "extra drift",
    )
    raw = observations()
    d = {k: v[raw["test"]] for k, v in raw.items()}
    ref = json.loads((INPUT / "transfer.json").read_text())["results"]
    with np.load(ROOT / "extra.npz") as f:
        normal = trial(d, f, 0)
        print("normal done", flush=True)
        delay = trial(d, f, 172800)
    return {
        name: evaluate(frame, mask, normal, delay, ref[name]["all"]["joint"]["workload"])
        for name, mask, frame in windows(d)
    }


if __name__ == "__main__":
    require(
        checksum(HERE / "tilt.md") == PLAN and sys.argv[1:] in ([], ["extra"]), "plan or arguments"
    )
    other = len(sys.argv) > 1
    name = "extra" if other else "source"
    write(
        ROOT / ("tilt-" + name + ".json"),
        dict(
            plan=PLAN,
            source=checksum((HERE if other else INPUT) / (name + ".json")),
            results=extra() if other else {k: panel(k) for k in PANELS},
        ),
    )
