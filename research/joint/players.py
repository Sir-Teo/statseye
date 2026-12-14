"""W72. Calibrate associations without changing W24 player predictions."""

import json
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, PREV, STATS, inputs, mass
from research.margins.model import compare
from research.walkforward.clock import blocks, monday
from statseye.copula import RankCopula, ranks

from .data import HERE, ROOT

STATS4 = STATS[:4]


def extract(d, pin):
    observed, median, hit = {}, {}, {}
    for j, k in enumerate(STATS4, 1):
        p = mass(CACHE, pin, k)
        y = d["y"][:, j].astype(int)
        i = np.arange(len(p))
        require((y == d["y"][:, j]).all() and ((y >= 0) & (y < p.shape[1])).all(), "wrong target")
        c = p.cumsum(1)
        actual = p[i, y]
        observed[k] = ranks(c[i, y] - actual, actual)
        idx = np.argmin(abs(c[:, :-1] - 0.5), axis=1)
        median[k] = 1 - c[i, idx]
        hit[k] = y > idx
    return observed, median, hit


def history(cut, ready, x, y, *, weight=None, prior=500.0):
    times, index = np.unique(cut, return_inverse=True)
    tables = np.empty((len(times), 6, 6))
    model = RankCopula(prior=prior)
    for n, (t, _, past) in enumerate(blocks(cut, ready)):
        require(times[n] == t, "time grouping drift")
        if len(past):
            model.learn(x[past], y[past], 1.0 if weight is None else weight[past])
        tables[n] = model.density
    return tables, index


def likelihood(density, x, y):
    return np.einsum("bi,bij,bj->b", x, density, y)


def binary(density, p, q, left, right):
    require(np.all((p > 0) & (p < 1) & (q > 0) & (q < 1)), "invalid threshold")
    both = p * q * likelihood(density, ranks(1 - p, p), ranks(1 - q, q))
    joint = np.column_stack((1 - p - q + both, q - both, p - both, both))
    product = np.column_stack(((1 - p) * (1 - q), (1 - p) * q, p * (1 - q), p * q))
    i = np.arange(len(p))
    j = 2 * left.astype(int) + right.astype(int)
    require((joint > 0).all(), "lost probability")
    y = j == 3
    return dict(
        exact=-np.log(joint[i, j]),
        independent=-np.log(product[i, j]),
        brier=(both - y) ** 2,
        base=(p * q - y) ** 2,
        observed=y.astype(float),
        both=both,
        product=p * q,
    )


def evaluate(d, x, y, p, q, a, b):
    cut = d["cut"]
    played = d["y"][:, 0] > 0
    ready = np.where(played, d["ready"], np.inf)
    tables, i = history(cut, ready, x, y)
    delayed, _ = history(cut, ready + 48 * 3600, x, y)
    pivot = np.sort(cut)[len(cut) // 2]
    future = ready > pivot
    alt, _ = history(cut, ready, np.where(future[:, None], x[:, ::-1], x), y)
    changed = (tables != alt).any((1, 2))
    require(not changed[i[cut <= pivot]].any() and changed.any(), "release audit failed")
    result = dict(audit=dict(prior=int((cut <= pivot).sum()), changed=int(changed.sum())))
    delta = -np.log(likelihood(tables[i], x, y))
    lag = -np.log(likelihood(delayed[i], x, y))
    binary_scores = binary(tables[i], p, q, a, b)
    for k, year in (("full", 2026), ("partial", 2027)):
        mask = (d["year"] == year) & played
        week = monday(cut[mask])
        r = compare(week, np.zeros(mask.sum()), delta[mask], 6)
        result[k] = dict(
            appearances=int(mask.sum()),
            weeks=r["clusters"],
            delta=r["delta"],
            interval=r["interval"],
            delayed=float(lag[mask].mean()),
            median={key: float(v[mask].mean()) for key, v in binary_scores.items()},
        )
    return tables, result


def run():
    d, pin = inputs()
    obs, p, hit = extract(d, pin)
    saved = dict(cut=np.unique(d["cut"]))
    report = {}
    for a, b in combinations(STATS4, 2):
        k = a + "_" + b
        saved[k], report[k] = evaluate(d, obs[a], obs[b], p[a], p[b], hit[a], hit[b])
        print(k, report[k]["full"], flush=True)
    path = ROOT / "players.npz"
    np.savez(path, **saved)
    out = dict(
        results=report,
        forecast=checksum(path),
        plan=checksum(HERE / "players.md"),
        inputs=checksum(PREV / "tails.json"),
    )
    (ROOT / "players.json").write_text(
        json.dumps(out, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
