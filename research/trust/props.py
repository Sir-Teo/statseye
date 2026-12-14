"""Test generic pooling and count innovations on the original W17 contracts."""

import json
import os

import numpy as np
from scipy.special import ndtri

from research.arena.data import checksum, require
from research.dispersion.pooled import limits
from research.dynamic.market import DELAYS, UNITS
from research.execution.attribution import attach, order
from research.prior.pooled import bootstrap
from research.visibility.archive import measure, one

from .data import HERE, ROOT, save
from .pool import histories, inputs, pool, regression

NAMES = ("global", "conditional", "rich", "additive")
PAIRS = tuple((k, b) for k in NAMES for b in ("midpoint", "W17"))


def sibling(event, pid, cut, gap):
    """Mean current disagreement on the player's other available stats at this cutoff."""
    _, group = np.unique(np.rec.fromarrays([event, pid, cut]), return_inverse=True)
    n = np.bincount(group)[group] - 1
    return (np.bincount(group, weights=gap)[group] - gap) / np.maximum(1, n), n


def binary(v):
    return np.column_stack((1 - v, v))


def innovation(d):
    p, q = d["sports"], d["midpoint"]
    # Shift the Gaussian location to reproduce the midpoint at this strike.
    return np.clip(
        (d["actual"] - d["mu"]) / d["sd"] + ndtri(np.clip(p, 0.001, 0.999)) - ndtri(q), -4, 4
    )


def fit(d, delay=0):
    p, q, y = d["sports"], d["midpoint"], d["y"]
    keys = [((a, b),) for a, b in zip(d["pid"], d["stat"], strict=True)]
    panel = dict(
        cut=d["cut"],
        ready=d["ready"],
        keys=keys,
        market=binary(q),
        sports=binary(p),
        target=binary(y),
        width=d["width"],
        age=d["age"],
    )
    x, clock = inputs(panel, delay)
    other, n = sibling(d["event"], d["pid"], d["cut"], p - q)
    shock = innovation(d)
    h = histories(keys, d["cut"], clock, np.column_stack((y - q, y - p, shock)))[:, 1:]
    signed = np.column_stack((other, h))
    extra = np.column_stack((4 * other * np.sign(p - q), n / 4, 4 * h * np.sign(p - q)[:, None]))
    pred, weights = {}, {}
    for k, design in [
        ("global", x[:, :1]),
        ("conditional", x),
        ("rich", np.column_stack((x, extra))),
    ]:
        v, weights[k] = pool(panel, clock, design)
        pred[k] = v[:, 1]
    design = np.column_stack((p - q, q - 0.5, signed, (p - q)[:, None] * x[:, 1:]))
    delta = regression(d["cut"], clock, design, np.ones(len(y)), y - q, 10.0)
    pred["additive"] = np.clip(q + np.clip(delta, -0.08, 0.08), 0.01, 0.99)
    return pred, weights


def load(name):
    meta = json.loads((HERE / "data.json").read_text())
    path = ROOT / f"{name}.npz"
    require(
        meta["plan"] == checksum(HERE / "plan.md") and checksum(path) == meta[name]["file"],
        "forecast panel drift",
    )
    with np.load(path) as f:
        return dict(f)


def compare(d, fit=fit, primary="rich"):
    pred, w = fit(d)
    ix = d["ix"]
    pivot = np.sort(d["cut"][ix])[len(ix) // 2] + 3600
    before = d["cut"] <= pivot
    after = d["ready"] > pivot
    fake = dict(d)
    fake["actual"] = np.where(after, 0.0, d["actual"])
    fake["y"] = np.where(after, 1 - d["y"], d["y"])
    perturbed, _ = fit(fake)
    changed = {}
    for k, v in pred.items():
        changed[k] = int((abs(v - perturbed[k]) > 1e-12).sum())
        require(changed[k] and np.array_equal(v[before], perturbed[k][before]), "feedback clock")
    lag, _ = fit(d, 48 * 3600)
    pred["delayed"] = lag[primary]
    audit = dict(
        prior=int(before.sum()),
        pending=int((after & before).sum()),
        changed=changed,
        mean_weight={k: float(v[ix].mean()) for k, v in w.items()},
    )
    # No settlement, future path, grading or W17 price input participates in fitting.
    table = {
        k: d[k][ix]
        for k in ("cut", "event", "ticker", "midpoint", "width", "age", "y", "sports", "stat")
    }
    table.update({k: v[ix] for k, v in pred.items()})
    table.update({k: d[k] for k in ("W17", "paid", "future")})
    return table, audit


def metrics(d, pairs, primary):
    y = d["y"]
    valid = np.isfinite(y)
    yield valid.astype(float)
    for k, b in pairs:
        yield np.where(valid, (d[k] - y) ** 2 - (d[b] - y) ** 2, 0)
    for unit in UNITS:
        for _, _, profit, _ in measure(order(d, primary, unit)):
            yield profit


def scores(d, names):
    ok = np.isfinite(d["y"])
    y = d["y"][ok]
    out = {}
    for k in ("midpoint", "sports", "W17", *names, "delayed"):
        v = d[k][ok]
        require(np.isfinite(v).all() and ((v >= 0) & (v <= 1)).all(), "score input")
        p = np.where(y == 1, v, 1 - v)
        out[k] = dict(
            brier=float(((v - y) ** 2).mean()),
            log_loss=float(-np.log(p).mean()) if p.min() > 0 else None,
            zeros=int((p == 0).sum()),
        )
    return dict(n=len(ok), graded=len(y), scores=out)


def report(a, b, *, primary="rich", names=NAMES, pairs=PAIRS, controls=("midpoint", "W17")):
    both = attach(a, b)
    require(not set(a["event"]).intersection(b["event"]), "market overlap")
    pin = json.loads((HERE.parent / "possessions" / "market.json").read_text())
    result = {}
    for name, d in [("prior", a), ("recent", b), ("combined", both)]:
        target = pin[name]
        row = scores(d, names)
        require(
            row["n"] == target["n"]
            and row["graded"] == target["graded"]
            and abs(row["scores"]["W17"]["brier"] - target["brier"]["W17"]) < 1e-12,
            "W17 disagreement",
        )
        row["execution"] = {str(u): one(d, primary, u) for u in UNITS}
        result[name] = row
        print(name, {k: round(v["brier"], 7) for k, v in row["scores"].items()}, flush=True)
    passed = execution = True
    keys = [
        f"{unit}/{delay}/{kind}"
        for unit in UNITS
        for delay, kind, _, _ in measure(order(a, primary, unit))
    ]
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, lambda d: metrics(d, pairs, primary))
        comparisons = {
            k + "_vs_" + base: limits(draws[:, i] / draws[:, 0], len(pairs))
            for i, (k, base) in enumerate(pairs, 1)
        }
        net = {
            k: limits(v, len(keys)) for k, v in zip(keys, draws[:, 1 + len(pairs) :].T, strict=True)
        }
        result[group] = dict(n=n, comparisons=comparisons, net=net)
        passed &= all(
            comparisons[primary + "_vs_" + ref]["simultaneous"][1] < 0 for ref in controls
        )
        execution &= all(
            net[f"100/{delay}/{kind}"]["simultaneous"][0] > 0
            for delay in DELAYS
            for kind in ("volume", "worst")
        )
    result.update(accuracy_gate=passed, cost_gate=execution)
    return result


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    a, prior = compare(load("prior"))
    b, recent = compare(load("recent"))
    out = report(a, b)
    save(
        "props",
        dict(inputs=checksum(HERE / "data.json"), audit=dict(prior=prior, recent=recent), **out),
    )


if __name__ == "__main__":
    main()
