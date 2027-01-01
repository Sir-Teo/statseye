"""W373–374. Predict actual changes in workload from the first half alone."""

import json
from time import monotonic

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.intermission.model import learn
from research.linked.data import compare
from research.walkforward.clock import monday
from statseye.remainder import replay_remainder
from statseye_lab.exposure import tilt_workloads

from . import history
from .calendar import HERE, PANELS, ROOT, group, panel, sample

ARMS = ("timing", "history", "boost", "ensemble", "delay")
PAIRS = [(k, "base") for k in ARMS]


def trees(x, y, test, warm, week, ready):
    seen = np.zeros_like(y)
    cells = learn(x, seen, y, warm)
    p = replay_remainder(cells, seen, y, size=193, decision=week, released=ready, evaluate=test)
    return 0.999 * (p @ np.eye(37)[group(np.arange(193))]) + 0.001 / 37


def mean_shift(p, target):
    mean = p @ np.arange(p.shape[1])
    proposed = np.clip(mean + np.clip(0.65 * (target - mean), -3, 3), 0.5, 30.0)
    result = np.stack(
        [tilt_workloads(row[None, :], goal)[0] for row, goal in zip(p, proposed, strict=True)]
    )
    np.testing.assert_allclose(result @ np.arange(p.shape[1]), proposed, atol=1e-9, rtol=0)
    return result


def boost(d, x, remaining, week, ready, test):
    label = remaining - 0.5 * d["prior_minutes"]
    pred = np.full(len(label), np.nan)
    for t in np.unique(week[test]):
        fit = ready <= t
        ix = test & (week == t)
        require(not (fit & ix).any() and fit.any(), "invalid training span")
        model = HistGradientBoostingRegressor(
            max_iter=100,
            max_leaf_nodes=12,
            min_samples_leaf=75,
            learning_rate=0.06,
            l2_regularization=10,
            early_stopping=False,
            random_state=372,
        )
        model.fit(x[fit], label[fit])
        pred[ix] = 0.5 * d["prior_minutes"][ix] + model.predict(x[ix])
    require(np.isfinite(pred[test]).all(), "missing update")
    return pred[test]


def generate(key):
    d, warm, test = panel(key)
    q, _ = sample(key)
    np.testing.assert_array_equal(q["index"], d["index"][test])
    moves = history.load(d)
    remaining = d["y"][:, 0] - d["minutes"]
    actual = np.maximum(0, np.rint(remaining * 4).astype(int))
    week = monday(d["at"])
    result = {}
    for lag in (0, 172800):
        ready = d["ready"] + lag
        require(ready[warm].max() <= week[test].min(), "late warmup")
        x, count = history.designs(d, moves, lag)
        full = trees(x["history"], actual, test, warm, week, ready)
        raw = boost(d, x["history"], remaining, week, ready, test)
        shifted = mean_shift(full, raw)
        ensemble = 0.5 * (shifted + q["work"])
        if lag:
            result["delay"] = ensemble
        else:
            result.update(
                timing=trees(x["timing"], actual, test, warm, week, ready),
                history=full,
                boost=shifted,
                ensemble=ensemble,
                missing=count[test] == 0,
            )
        print(key, lag, flush=True)
    path = ROOT / (key + "-updates.npz")
    np.savez_compressed(path, **result, index=q["index"])
    return checksum(path)


def read(key, pin=None):
    q, reader = sample(key)
    if pin is None:
        ref = json.loads((HERE / "predict.json").read_text())
        require(
            ref["plan"] == checksum(HERE / "predict.md") == history.PLAN
            and ref["calendar"] == checksum(HERE / "calendar.json"),
            "update design changed",
        )
        pin = ref[key]["file"]
    path = ROOT / (key + "-updates.npz")
    require(checksum(path) == pin, "wrong update")
    with np.load(path) as f:
        np.testing.assert_array_equal(f["index"], q["index"])
        q["missing"] = f["missing"]
        return q, reader, dict(base=q["work"], **{k: f[k] for k in ARMS})


def grade(key, pin):
    q, _, estimates = read(key, pin)
    y = q["bin"]
    frame = dict(cut=q["at"], event=q["event"])
    groups = dict(
        early=q["early"],
        late=~q["early"],
        missing=q["missing"],
        foul=q["foul"] >= 3,
        small=q["minutes"] < 6,
    )
    metrics = {}
    for k, p in estimates.items():
        np.testing.assert_allclose(p.sum(1), 1, atol=1e-12, rtol=0)
        require((p > 0).all(), "zero mass")
        metrics[k] = dict(
            **score(p, y),
            mae=abs(p @ np.arange(p.shape[1]) - y),
            short=(p[:, :3].sum(1) - (y <= 2)) ** 2,
        )
    out = {}
    for name in ("rps", "mae", "exact", "short"):
        vals = {k: m[name] for k, m in metrics.items()}
        checks = compare(frame, {k: (vals["base"], vals[k]) for k in ARMS})
        for k, r in checks.items():
            r["groups"] = {
                g: dict(n=int(ix.sum()), delta=(vals[k] - vals["base"])[ix].mean())
                for g, ix in groups.items()
                if ix.any()
            }
            r["passed"] = bool(
                max(r[g]["interval"][1] for g in ("game", "week")) < 0
                and max(r["groups"][g]["delta"] for g in ("early", "late")) < 0
            )
        out[name] = checks
        print(
            key,
            name,
            [(k, round(r["delta"], 5), r["passed"]) for k, r in checks.items()],
            flush=True,
        )
    return dict(file=pin, results=out)


def run():
    start = monotonic()
    result = {k: grade(k, generate(k)) for k in PANELS}
    write(
        ROOT / "predict.json",
        dict(
            plan=history.PLAN,
            calendar=checksum(HERE / "calendar.json"),
            timing=checksum(HERE / "timing.json"),
            **result,
        ),
    )
    print(monotonic() - start)


if __name__ == "__main__":
    run()
