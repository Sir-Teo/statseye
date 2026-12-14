"""W273. Change only the estimated effect of teammates on a tight quote."""

import json

import numpy as np
from scipy.special import ndtr, ndtri

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, quotes, width
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import execution_data, inputs
from statseye.nba_features import STATS

from .data import HERE, PLAN, ROOT

SCALE = dict(pts=7, reb=3, ast=2.5, fg3m=1.5, pra=10)


def tight(bars):
    price, age = quotes(bars[:, None, -3:, :])
    ask = price[:, 0, -1]
    w = width(ask)
    ok = (w > 1e-9) & (w <= 0.01 + 1e-9) & ((ask > 0) & (ask < 1)).all(axis=1)
    return ok, ask, age[:, 0, -1]


def shift(midpoint, change, scale):
    move = ndtr(ndtri(midpoint) + change / scale) - midpoint
    return midpoint + np.clip(move, -0.08, 0.08)


def forecast(d, mu):
    index = {(e, p): i for i, (e, p) in enumerate(zip(mu["event"], mu["pid"], strict=True))}
    require(len(index) == len(mu["pid"]), "duplicate candidate")
    rows = np.array([index[e, p] for e, p in zip(d["event"], d["pid"], strict=True)])
    np.testing.assert_array_equal(mu["cut"][rows], d["cut"])
    j = np.array([STATS.index(k) for k in d["stat"]])
    scale = np.array([SCALE[k] for k in d["stat"]])
    p = {}
    for h in ("30", "blind"):
        base = mu[h + "_W9"][rows, j]
        for k in ("combined", "sports"):
            change = mu[h + "_" + k][rows, j] - base
            p[h + "_" + k] = shift(d["midpoint"], change, scale)
    return p


def run():
    pin = json.loads((HERE / "replay0.json").read_text())
    file = ROOT / "means.npz"
    require(
        checksum(file) == pin["means"] and checksum(HERE / "plan.md") == pin["plan"] == PLAN,
        "forecast drift",
    )
    tab, book, bars = inputs()
    ok, ask, age = tight(book["bars"][tab["i"], tab["j"]])
    ix = np.flatnonzero(ok & tab["known"])
    d = {k: tab[k][ix] for k in ("ticker", "event", "pid", "stat", "paid", "ready")}
    d.update(cut=tab["t30"][ix], ask=ask[ix], age=age[ix], midpoint=mid(ask[ix]), index=ix)
    require(len(set(d["ticker"])) == len(ix) and (d["ready"] > d["cut"]).all(), "bad settlements")
    with np.load(file) as f:
        p = forecast(d, dict(f))
    loss = {k: (v - d["paid"]) ** 2 for k, v in dict(midpoint=d["midpoint"], **p).items()}
    pairs = [(k, "midpoint") for k in p] + [
        (h + "_combined", h + "_sports") for h in ("30", "blind")
    ]
    tests = paired(d, loss, pairs)
    path = execution_data(d, bars, 30)
    results = simulate(d, path, p, tests)
    write(
        ROOT / "market.json",
        dict(
            replay=checksum(HERE / "replay0.json"),
            plan=PLAN,
            prices=checksum(HERE.parent / "lateprops/archive.json"),
            settlement=checksum(HERE.parent / "lateprops/sports.json"),
            tight=int(ok.sum()),
            known=len(ix),
            games=len(set(d["event"])),
            fresh=int((age[ix] == 0).sum()),
            mse={k: v.mean() for k, v in loss.items()},
            tests=tests,
            execution=results,
        ),
    )
    print(len(ix), results["passed"], flush=True)


if __name__ == "__main__":
    run()
