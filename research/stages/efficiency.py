"""W438–443. Conditional conversion probabilities over forecast workloads."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.conversion import data, tennis
from research.universal.tour import TOURS
from research.walkforward.clock import monday
from statseye.conversion import conversion_joint
from statseye_lab.efficiency import WorkloadAdjustment, workload_joint

from .paired import compare
from .study import HERE, ROOT

PLAN = "921ba5269b665aa6a9b618628b659ec4e85277583f04e36542b15396132133ab"
PAIRS = [("workload", "base"), ("workload", "offset"), ("offset", "base")]


def predict(p, direct, rate, week, ready, a, b):
    require(
        (ready > week).all() and ((a >= b) & (b >= 0) & (a < p.shape[1])).all(), "invalid feedback"
    )
    curves = dict(
        base=np.broadcast_to(rate[:, None], p.shape),
        offset=np.empty_like(p),
        workload=np.empty_like(p),
    )
    for t in np.unique(week):
        fit = np.flatnonzero(ready <= t)
        use = week == t
        for k in ("offset", "workload"):
            model = WorkloadAdjustment.fit(
                p[fit], direct[fit], rate[fit], a[fit], b[fit], varying=k == "workload"
            )
            curves[k][use] = model.rates(p[use], direct[use], rate[use])
    return curves


def evaluate(d, f, early, lag):
    p, direct, rate = (f[("lag_" if lag else "") + k] for k in ("a", "b", "primary"))
    a, b = d["a"], d["b"]
    week = monday(d["cut"])
    ready = d["ready"] + lag
    pred = predict(p, direct, rate, week, ready, a, b)
    if not lag:
        future = ready > week[early].max()
        altered = predict(
            p, direct, rate, week, ready, np.where(future, 2, a), np.where(future, 0, b)
        )
        for k in ("offset", "workload"):
            np.testing.assert_array_equal(pred[k][early], altered[k][early])
            require((pred[k][~early] != altered[k][~early]).any(), "ineffective mutation")
    exact = {}
    marginal = dict(direct=score(direct, b)["rps"].mean())
    for k, curve in pred.items():
        joint_loss = []
        margins = []
        for pos in range(0, len(a), 256):
            ix = slice(pos, pos + 256)
            joint = workload_joint(p[ix], curve[ix])
            np.testing.assert_allclose(joint.sum(2), p[ix], atol=1e-12, rtol=0)
            if k == "base":
                np.testing.assert_allclose(
                    joint, conversion_joint(p[ix], rate[ix]), atol=1e-12, rtol=0
                )
            joint_loss.append(-np.log(joint[np.arange(len(a[ix])), a[ix], b[ix]]))
            margins.append(joint.sum(1))
        exact[k] = np.concatenate(joint_loss)
        marginal[k] = score(np.vstack(margins), b)["rps"].mean()
    return exact, marginal


def run(name):
    tours = name in TOURS
    raw, _ = (tennis if tours else data).load(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    path = data.ROOT / (name + "-fit.npz")
    ref = json.loads((data.HERE / ("tennis-fit.json" if tours else "fit.json")).read_text())
    require(checksum(path) == ref[name]["file"], "changed upstream model")
    with np.load(path) as f:
        early = f["early"]
        loss, rps = evaluate(d, f, early, 0)
        delay, lagged = evaluate(d, f, early, 172800)
    orig = json.loads((data.HERE / ("tennis.json" if tours else "grade.json")).read_text())
    expected = orig["panels"][name]["results"]["joint"]["means"]["primary"]
    np.testing.assert_allclose(loss["base"].mean(), expected, atol=1e-12, rtol=0)
    tests = compare(
        dict(d, first=early), np.ones(len(early), bool), dict(normal=loss, delay=delay), PAIRS, 18
    )
    means = {k: float(v.mean()) for k, v in loss.items()}
    print(name, means, [k for k, v in tests.items() if v["passed"]], flush=True)
    return dict(
        n=len(early), source=checksum(path), joint=means, rps=rps, delayed_rps=lagged, tests=tests
    )


if __name__ == "__main__":
    require(checksum(HERE / "efficiency.md") == PLAN, "changed design")
    ROOT.mkdir(parents=True, exist_ok=True)
    report = {k: run(k) for k in (*data.PANELS, *TOURS)}
    write(ROOT / "efficiency.json", dict(plan=PLAN, results=report))
