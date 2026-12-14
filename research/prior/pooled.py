"""Post-hoc replication summary. Resample games or weeks inside each archive."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import DELAYS, UNITS
from research.dynamic.state import DAY
from research.edge.execution import fee, intents
from research.edge.models import week_start
from research.edge.selection import build
from research.rotation.forecast import ROOT as W4
from research.tight.fetch import previous

from .archive import HERE, ROOT
from .evaluate import panel

MODELS = (
    "W1",
    "injury",
    "dynamic",
    "dynamic_lag",
    "multiple",
    "discounted",
    "switch",
    "nested_accuracy",
    "nested_cost",
    "W4_lag",
)


def archives():
    old = panel()
    tight = (old["width"] <= 0.01 + 1e-10) & (week_start(old["cut"]) >= old["cut"].min() + 21 * DAY)
    prior = json.loads((HERE / "results.json").read_text())
    require(
        checksum(ROOT / "market.npz") == prior["evidence"]["market.npz"], "prior forecast mismatch"
    )
    with np.load(ROOT / "market.npz") as f:
        require(np.array_equal(f["ticker"], old["ticker"]), "prior alignment")
        a = {k: f[k][tight] for k in f.files}
    a.update({k: old[k][tight] for k in ("y", "cut", "event", "paid", "width", "future")})
    recent = json.loads(Path("research/dynamic/market.json").read_text())
    rotation = json.loads(Path("research/rotation/market.json").read_text())
    require(
        checksum(W4 / "market.npz") == rotation["forecast"]
        and checksum(W4.parent / "dynamic/market.npz") == recent["forecasts"],
        "recent forecast mismatch",
    )
    offers, prices, _, paid, _ = build()
    keys = [r[4] for r in offers]
    with np.load(W4.parent / "dynamic/market.npz") as f:
        mapping = {s: i for i, s in enumerate(f["ticker"])}
        ix = np.array([mapping[s] for s in keys])
        b = {k: f[k][ix] for k in f.files}
    with np.load(W4 / "market.npz") as f:
        require(np.array_equal(f["ticker"][ix], keys), "rotation alignment")
        b["W4_lag"] = f["stack_dynamic_lag"][ix]
    q = previous()
    mapping = {s: i for i, s in enumerate(q["ticker"])}
    with np.load(W4 / "props.npz") as f:
        require(np.array_equal(f["ticker"], q["ticker"]), "sports alignment")
        p = f["stack"]
        b["W4_sports"] = np.array([p[mapping[k]] if k in mapping else np.nan for k in keys])
    b.update(
        event=np.array([r[0] for r in offers]),
        cut=np.array([r[5] for r in offers]),
        width=np.array([r[7] for r in offers]),
        future=prices[:, :3],
        paid=paid,
        y=np.array([q["y"][mapping[k]] if k in mapping else np.nan for k in keys]),
    )
    require(
        set(a) == set(b) and not set(a["event"]).intersection(b["event"]), "overlapping samples"
    )
    for part, report in ((a, prior), (b, recent)):
        good = np.isfinite(part["y"])
        for k in MODELS:
            original = rotation["runs"]["stack"] if part is b and k == "W4_lag" else report
            tag = "dynamic_lag" if original is not report else k
            target = original["scores"] if original is not report else original["scores"]["tight"]
            require(
                abs(float(np.mean((part[k][good] - part["y"][good]) ** 2)) - target["brier"][tag])
                < 1e-12,
                "archive probability drift",
            )
            for unit in UNITS:
                for j, minute in enumerate(DELAYS):
                    profit, matched = net(part, k, unit, j)
                    row = original["execution"][tag][f"{unit}/{minute}"]
                    require(
                        matched.sum() == row["matched"] and abs(profit.sum() - row["net"]) < 1e-9,
                        "archive execution drift",
                    )
    return a, b


def net(d, name, unit, delay):
    q, w = d["midpoint"], d["width"]
    asks = np.column_stack((q + w / 2, 1 - q + w / 2))
    active, side, _ = intents(
        d[name],
        asks,
        np.ones(len(q), bool),
        unit=unit,
        extra=d["extra"][:, None] if name == "nested_cost" else 0.0,
    )
    idx = np.arange(len(q))
    price = d["future"][idx, delay, side]
    ok = active & np.isfinite(price) & (price > 0) & (price < 1) & (price <= asks[idx, side] + 1e-9)
    require(np.isfinite(d["paid"]).all(), "missing payout")
    profit = np.where(side, 1 - d["paid"], d["paid"]) - price - fee(price, unit=unit)
    return np.where(ok, profit, 0.0), ok


def bootstrap(a, b, group, metrics):
    rng = np.random.default_rng(20261214)
    n = 20000
    draws = 0
    support = 0
    for part in (a, b):
        key = part["event"] if group == "game" else week_start(part["cut"])
        _, ids = np.unique(key, return_inverse=True)
        m = ids.max() + 1
        support += m
        data = np.column_stack([np.bincount(ids, weights=v) for v in metrics(part)])
        samples = np.empty((n, data.shape[1]))
        for i in range(0, n, 500):
            samples[i : i + 500] = rng.multinomial(m, np.full(m, 1 / m), size=500) @ data
        draws += samples
    return draws, int(support)


def run():
    a, b = archives()
    pairs = [("W4_sports", "sports_old"), ("sports_new", "sports_old"), ("W4_sports", "sports_new")]
    pairs.extend((k, "midpoint") for k in (*MODELS, "W4_sports"))
    settings = [(k, u, j) for k in MODELS for u in UNITS for j in range(3)]

    def metrics(d):
        good = np.isfinite(d["y"])
        yield good.astype(float)
        for k, ref in pairs:
            delta = (d[k] - d["y"]) ** 2 - (d[ref] - d["y"]) ** 2
            yield np.where(good, delta, 0.0)
        for s in settings:
            yield net(d, *s)[0]

    jnt = {k: np.concatenate((a[k], b[k])) for k in a}
    good = np.isfinite(jnt["y"])
    scores = {
        k: float(np.mean((jnt[k][good] - jnt["y"][good]) ** 2))
        for k in (*MODELS, "midpoint", "sports_old", "sports_new", "W4_sports")
    }
    result = dict(
        n=int(good.sum()), contracts=len(good), scores=scores, comparisons={}, execution={}
    )
    for unit in ("game", "week"):
        boot, n = bootstrap(a, b, unit, metrics)
        result[unit] = n
        for i, (name, ref) in enumerate(pairs, 1):
            row = result["comparisons"].setdefault(
                name + " - " + ref, dict(delta=scores[name] - scores[ref])
            )
            calc = boot[:, i] / boot[:, 0]
            tail = 0.025 / len(pairs)
            row[unit] = dict(
                interval=np.quantile(calc, [0.025, 0.975]).tolist(),
                simultaneous=np.quantile(calc, [tail, 1 - tail]).tolist(),
            )
        for i, s in enumerate(settings, len(pairs) + 1):
            name, u, j = s
            profit, matches = net(jnt, *s)
            _, ids = np.unique(jnt["event"], return_inverse=True)
            totals = np.bincount(ids, weights=profit)
            row = (
                result["execution"]
                .setdefault(name, {})
                .setdefault(
                    f"{u}/{DELAYS[j]}",
                    dict(
                        matched=int(matches.sum()),
                        net=float(profit.sum()),
                        without_five=float(np.sort(totals)[:-5].sum()),
                    ),
                )
            )
            tail = 0.025 / len(settings)
            row[unit] = dict(
                interval=np.quantile(boot[:, i], [0.025, 0.975]).tolist(),
                simultaneous=np.quantile(boot[:, i], [tail, 1 - tail]).tolist(),
            )
    (ROOT / "pooled.json").write_text(
        json.dumps(result, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )
    print(scores)
    print(result["comparisons"]["W4_lag - midpoint"])


if __name__ == "__main__":
    run()
