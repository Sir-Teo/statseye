"""W79–80. Release-aware updates of price errors and price changes."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.execution.attribution import order
from research.visibility.archive import measure, one
from research.walkforward.clock import blocks

from .data import ROOT, compare, interval, load, resample, save


def features(d):
    info = load("space")
    np.testing.assert_array_equal(info["ticker"], d["ticker"])
    group = np.column_stack((np.ones(len(d["cut"])), *[d["stat"] == k for k in STATS]))
    base = (d["sports"] - d["midpoint"])[:, None] * group
    extra = (info["tree"] - d["sports"])[:, None] * group
    return dict(control=base, linked=np.column_stack((base, extra)), incremental=extra)


def adjust(x, cut, ready, base, label, *, floor=0.01):
    require(np.isfinite(x).all() and np.isfinite(base).all(), "bad features")
    gram = 10 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    out = np.empty(len(base))
    for t, ix, past in blocks(cut, ready):
        if len(past):
            require(
                ready[past].max() <= t and np.isfinite(label[past]).all(), "unreleased feedback"
            )
            gram += x[past].T @ x[past]
            rhs += x[past].T @ (label[past] - base[past])
        correction = x[ix] @ np.linalg.solve(gram, rhs)
        out[ix] = np.clip(base[ix] + np.clip(correction, -0.08, 0.08), floor, 1 - floor)
    return out


def outcomes(d, x):
    y = d["y"]
    cut = d["cut"]
    ready = np.where(np.isfinite(y), d["ready"], np.inf)
    pivot = np.sort(cut)[len(cut) // 2]
    earlier = cut <= pivot
    stress = np.where(ready > pivot, 1 - y, y)
    models = {}
    audit = {}
    for name, features in x.items():
        base = d["W17"] if name == "incremental" else d["midpoint"]
        models[name] = adjust(features, cut, ready, base, y)
        models[name + "_late"] = adjust(features, cut, ready + 48 * 3600, base, y)
        alt = adjust(features, cut, ready, base, stress)
        changed = models[name] != alt
        require(not changed[earlier].any() and changed.any(), "release corruption")
        audit[name] = dict(
            before=int(earlier.sum()),
            pending=int((earlier & (ready > pivot) & np.isfinite(y)).sum()),
            changed=int(changed.sum()),
        )
    pred = dict(models, midpoint=d["midpoint"], W17=d["W17"])
    loss = {k: (v - y) ** 2 for k, v in pred.items()}
    arms = {
        k + "_vs_" + ref: (loss[ref], loss[k])
        for k, ref in (
            ("linked", "midpoint"),
            ("linked", "control"),
            ("linked", "W17"),
            ("incremental", "W17"),
            ("incremental", "midpoint"),
        )
    }
    scores = compare(d, arms)
    report = dict(
        brier={k: float(np.nanmean(v)) for k, v in loss.items()}, scores=scores, audit=audit
    )
    return models, report


def movement(d, x):
    tests = {}
    coverage = {}
    for delay in (1, 3, 5):
        t = d["cut"]
        ask = d["close"][:, delay - 1]
        y = 0.5 * (1 + ask[:, 0] - ask[:, 1])
        known = np.isfinite(y)
        release = np.where(known, t + 60 * (delay + 1), np.inf)
        exposure = d["midpoint"]
        loss = {"carry": (y - exposure) ** 2}
        for k in ("control", "linked"):
            pred = adjust(x[k], t, release, exposure, y)
            loss[k] = (pred - y) ** 2
        coverage[str(delay)] = dict(observed=int(known.sum()), missing=int((~known).sum()))
        for ref in ("carry", "control"):
            tests[f"{delay}m_vs_{ref}"] = (loss[ref], loss["linked"])
    return dict(coverage=coverage, scores=compare(d, tests))


def profits(d):
    for k in ("linked", "incremental"):
        for unit in (100, 10000):
            for lag, kind, v, _ in measure(order(d, k, unit)):
                yield f"{k}/{unit}/{lag}/{kind}", v


def execution(d, results):
    models = ("linked", "incremental")
    stats = {k: {str(u): one(d, k, u) for u in (100, 10000)} for k in models}
    out = {}
    names = [name for name, _ in profits(d)]
    require(len(names) == len(set(names)) == 60, "wrong family")
    passed = dict.fromkeys(models, True)
    for group, draws, n in resample(d, lambda part: (v for _, v in profits(part))):
        table = {k: interval(v, 60) for k, v in zip(names, draws.T, strict=True)}
        for k in models:
            passed[k] &= results["scores"][k + "_vs_midpoint"][group]["interval"][1] < 0 and all(
                table[f"{k}/100/{lag}/worst"][0] > 0 for lag in (1, 3, 5)
            )
        out[group] = dict(intervals=table, n=n)
    return dict(performance=stats, bounds=out, passed=passed)


def run():
    d = load()
    x = features(d)
    forecasts, outcome = outcomes(d, x)
    d.update(forecasts)
    move = movement(d, x)
    economic = execution(d, outcome)
    path = ROOT / "corrections.npz"
    np.savez(path, ticker=d["ticker"], **forecasts)
    save("corrections", file=checksum(path), outcome=outcome, movement=move, execution=economic)
    print(outcome["brier"], economic["passed"])
    print(move["scores"])


if __name__ == "__main__":
    run()
