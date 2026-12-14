"""Reprice both frozen player archives and retain nonappearance payouts."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.market import inputs as flags_recent
from research.dispersion.pooled import align, limits
from research.dynamic.market import UNITS, price_models
from research.edge.models import week_start
from research.execution.attribution import attach, order
from research.frontier.counts import STATS5
from research.prior.evaluate import panel as old_panel
from research.prior.pooled import bootstrap
from research.redistribution.market import lines
from research.visibility.archive import measure, one
from research.walkforward.props import imply, panel

from .data import ROOT, save
from .fit import DAY
from .players import original_panel

KEYS = ("midpoint", "sports_full", "sports_W17", "full", "W17")
PAIRS = (("sports_W17", "sports_full"), ("W17", "full"), ("W17", "midpoint"))


def tail(mass, strike):
    require(len(mass) == len(strike) and np.all(strike >= 0), "invalid strike")
    cumulative = mass[:, ::-1].cumsum(1)[:, ::-1]
    return np.clip(
        np.column_stack((cumulative, np.zeros(len(mass))))[
            np.arange(len(strike)), np.minimum(strike, mass.shape[1])
        ],
        0,
        1,
    )


def value(d, lookup, prior, *, challenger=None):
    if prior:
        q = old_panel()
        signal = np.full(len(q["cut"]), np.nan)
        flags = q["flags"]
        ix = np.flatnonzero(
            (q["width"] <= 0.01 + 1e-10) & (week_start(q["cut"]) >= q["cut"].min() + 21 * DAY)
        )
        future = q["future"][ix]
        paid = q["paid"][ix]
    else:
        rows, q, idx, pmfs, cut, actual = panel()
        signal = imply(rows, idx, pmfs, cut, actual)
        _, flags, _ = flags_recent(q)
        ix, _, _, delayed, paid = lines(q)
        future = delayed[ix]
    pos = np.array([lookup[e, p] for e, p in zip(q["event"], q["pid"], strict=True)])
    require(np.array_equal(d["cut"][pos], q["cut"]), "pricing time")
    ref = json.loads((ROOT / "players.json").read_text())
    names = ("W13", "full")
    probs = {k: np.full(len(pos), np.nan) for k in names}
    if challenger is not None:
        probs["extra"] = np.full(len(pos), np.nan)
    for j, stat in enumerate(STATS5, 1):
        use = q["stat"] == stat
        path = ROOT / (stat + ".npz")
        require(checksum(path) == ref["mass"][stat], "probability drift")
        y = d["y"][pos[use]]
        strike = q["threshold"][use]
        label = np.where(y[:, 0] > 0, y[:, j] >= strike, np.nan)
        require(np.array_equal(q["y"][use], label, equal_nan=True), "contract outcome")
        with np.load(path) as f:
            for k in names:
                probs[k][use] = tail(f[k][pos[use]], strike)
        if challenger is not None:
            probs["extra"][use] = tail(challenger(stat)[pos[use]], strike)
    require(all(np.isfinite(v).all() for v in probs.values()), "missing props")
    pred = {k: price_models(q, signal, v, flags)[0]["dynamic_lag"] for k, v in probs.items()}
    a = {k: q[k][ix] for k in ("event", "ticker", "cut", "width", "midpoint", "y", "stat")}
    a.update(future=future, paid=paid, W17=pred["full"][ix], sports_W17=probs["full"][ix])
    if challenger is not None:
        a.update(extra_model=pred["extra"][ix], sports_extra_model=probs["extra"][ix])
    align(a, prior)
    require(
        len(ix) == (1213 if prior else 5253)
        and np.allclose(pred["W13"][ix], a["full"], atol=1e-10, rtol=0)
        and np.allclose(probs["W13"][ix], a["sports_full"], atol=1e-10, rtol=0),
        "pricing parity",
    )
    return a


def score(d):
    good = np.isfinite(d["y"])
    scores = {key: np.mean((d[key][good] - d["y"][good]) ** 2) for key in KEYS}
    return dict(
        n=len(good),
        graded=int(good.sum()),
        brier=scores,
        execution={k: {str(u): one(d, k, u) for u in UNITS} for k in ("full", "W17")},
    )


def metrics(d):
    good = np.isfinite(d["y"])
    yield good.astype(float)
    for name, ref in PAIRS:
        yield np.where(good, (d[name] - d["y"]) ** 2 - (d[ref] - d["y"]) ** 2, 0)
    for unit in UNITS:
        for _, _, profit, _ in measure(order(d, "W17", unit)):
            yield profit


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    original, *_ = original_panel()
    sub = original["year"] >= 2026
    d = {k: original[k][sub] for k in ("event", "pid", "cut", "y")}
    lookup = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["cut"]), "duplicate players")
    a, b = value(d, lookup, True), value(d, lookup, False)
    both = attach(a, b)
    require(not set(a["event"]).intersection(b["event"]), "overlap")
    path = ROOT / "market.npz"
    np.savez(path, **{k: both[k] for k in ("ticker", "event", "cut", *KEYS)})
    result = dict(players=checksum(ROOT / "players.json"), file=checksum(path))
    for name, data in (("prior", a), ("recent", b), ("combined", both)):
        result[name] = score(data)
        print(name, result[name]["brier"], flush=True)
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, metrics)
        report = dict(n=n, comparisons={}, net={})
        for i, (k, ref) in enumerate(PAIRS, 1):
            report["comparisons"][k + "_vs_" + ref] = limits(draws[:, i] / draws[:, 0], len(PAIRS))
        j = len(PAIRS) + 1
        for unit in UNITS:
            for delay, kind, _, _ in measure(order(a, "W17", unit)):
                report["net"][f"{unit}/{delay}/{kind}"] = limits(draws[:, j], 30)
                j += 1
        require(j == draws.shape[1], "metric count")
        result[group] = report
    save("market", result)


if __name__ == "__main__":
    run()
