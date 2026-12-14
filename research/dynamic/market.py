"""Prequential market residuals and strictly nested price and cost decisions."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.edge.archive import delayed
from research.edge.execution import fee, intents, report
from research.edge.models import week_start
from research.edge.selection import build
from research.frontier.counts import STATS5
from research.next.joint import design, predict
from research.tight.analysis import paired
from research.tight.fetch import previous
from research.walkforward.clock import blocks
from research.walkforward.longrun import sample
from research.walkforward.props import imply, panel, player_lags

from .state import DAY, HERE, ROOT, histories

DELAYS = (1, 3, 5)
UNITS = (100, 10000)


def sports(d):
    pins = json.loads((ROOT / "players.json").read_text())
    for key in ("pmfs", "means"):
        require(checksum(ROOT / (key + ".npz")) == pins[key], "sports archive drift")
    name = pins["inner"]["2027"]["chosen"]
    with np.load(ROOT / "pmfs.npz") as f:
        keys = dict(
            zip(zip(f["event"], f["player"], strict=True), range(len(f["event"])), strict=True)
        )
        ix = np.array([keys[k] for k in zip(d["event"], d["pid"], strict=True)])
        require((f["cut"][ix] == d["cut"]).all(), "wrong time")
        result = np.full(len(ix), np.nan)
        for s in STATS5:
            b = d["stat"] == s
            mass = f[name + "_" + s].astype(float)
            tail = mass[:, ::-1].cumsum(1)[:, ::-1]
            threshold = np.minimum(d["threshold"][b], mass.shape[1])
            result[b] = (
                np.column_stack((tail, np.zeros(len(mass))))[ix[b], threshold] / tail[ix[b], 0]
            )
    require(np.isfinite(result).all(), "missing prop probability")
    a = sample()
    ix0 = np.flatnonzero(a["year"][a["pg"]] == 2027)
    lookup = {(a["event"][a["pg"][i]], a["pids"][i]): i for i in ix0}
    j = np.array([lookup[k] for k in zip(d["event"], d["pid"], strict=True)])
    with np.load(ROOT / "means.npz") as f:
        flags = f["flags"][j]
    return result, flags


def price_models(d, sig, ind, flags):
    y, t, q = d["y"], d["cut"], d["midpoint"]
    ready = np.where(np.isfinite(y), np.maximum(t + 45000, d.get("received", t)), np.inf)
    z = design(q, d["own"], sig, d["news"], d["stat"])["revision"]
    updated = design(q, ind, sig, d["news"], d["stat"])["revision"]
    lag = player_lags(d, ready)
    ids = np.char.add(np.char.add(d["pid"], ":"), d["stat"])
    errors = (y - q)[:, None]
    mem = histories(ids, t, ready, errors)
    # Discounted Gaussian observation model for a local calibration offset.
    moments = histories(ids, t, ready, np.column_stack((errors, np.ones(len(q)))), alpha=(0.1,))
    bias = moments[:, 0] / (moments[:, 1] + 1.5)
    shift = flags.any(axis=1)
    features = np.column_stack((lag, mem, bias))
    specs = dict(
        injury=z,
        W1=np.column_stack((z, lag)),
        dynamic=updated,
        dynamic_lag=np.column_stack((updated, lag)),
        multiple=np.column_stack((updated, mem)),
        discounted=np.column_stack((updated, bias)),
        switch=np.column_stack(
            (
                updated,
                features,
                shift[:, None] * features,
                flags * (ind - q)[:, None],
                d["news"] * bias[:, None],
            )
        ),
    )
    gram = {k: np.eye(v.shape[1]) * 10 for k, v in specs.items()}
    rhs = {k: np.zeros(v.shape[1]) for k, v in specs.items()}
    out = {k: np.full(len(y), np.nan) for k in specs}
    log = []
    count = 0
    latest = -1
    for ts, rows, mature in blocks(t, ready):
        if len(mature):
            count += len(mature)
            latest = ready[mature[-1]]
            for k, x in specs.items():
                gram[k] += x[mature].T @ x[mature]
                rhs[k] += x[mature].T @ errors[mature, 0]
        if ts < t.min() + 7 * DAY:
            continue
        require(0 < latest <= ts and count > 0, "invalid price training")
        for k, x in specs.items():
            out[k][rows] = predict(x[rows], q[rows], np.linalg.solve(gram[k], rhs[k]))
        log.append(dict(cut=int(ts), last=int(latest), count=count))
    return dict(midpoint=q, **out), log


def stress(p, mask, asks, future, y, hurdle):
    scores = []
    for unit in UNITS:
        eligible, side, _ = intents(p, asks, mask, unit=unit, extra=hurdle)
        ix = np.flatnonzero(eligible)
        for delay in range(len(DELAYS)):
            price = future[ix, delay, side[ix]]
            ok = (
                np.isfinite(price)
                & (price > 0)
                & (price < 1)
                & (price <= asks[ix, side[ix]] + 1e-9)
            )
            j = ix[ok]
            profit = np.where(side[j], 1 - y[j], y[j]) - price[ok] - fee(price[ok], unit=unit)
            scores.append(float(profit.sum()))
    return min(scores)


def nested(d, models, asks, future, tight, outer):
    t, y = d["cut"], d["y"]
    starts = week_start(t)
    select = np.full(len(t), np.nan)
    trade = np.full(len(t), np.nan)
    extra = np.zeros(len(t))
    log = []
    for start in np.unique(starts[outer]):
        use = outer & (starts == start)
        inner = tight & np.isfinite(y) & (t >= t.min() + 7 * DAY) & (t + 1800 + 36 * 3600 <= start)
        require(not (inner & use).any(), "inner and outer windows")
        if not inner.any():
            # No eligible inner quote yet. Do not discard the week or use future prices.
            select[use] = trade[use] = models["midpoint"][use]
            log.append(
                dict(
                    start=int(start),
                    n=0,
                    latest=None,
                    accuracy="midpoint",
                    cost="midpoint",
                    hurdle=0.01,
                    worst_net=0.0,
                    brier={},
                    grid=[],
                )
            )
            continue
        brier = {}
        candidates = []
        for k, v in models.items():
            require(np.isfinite(v[inner | use]).all(), "invalid inner predictions")
            brier[k] = float(((v[inner] - y[inner]) ** 2).mean())
            for hurdle in (0.0, 0.02):
                candidates.append((stress(v, inner, asks, future, y, hurdle), k, hurdle))
        best = min(brier, key=brier.get)
        chosen = max(candidates, key=lambda item: item[0])
        require(chosen[0] >= 0, "no abstention")
        select[use] = models[best][use]
        trade[use] = models[chosen[1]][use]
        extra[use] = chosen[2]
        log.append(
            dict(
                start=int(start),
                n=int(inner.sum()),
                latest=int(t[inner].max() + 1800 + 36 * 3600),
                accuracy=best,
                brier=brier,
                cost=chosen[1],
                hurdle=0.01 + chosen[2],
                worst_net=chosen[0],
                grid=candidates,
            )
        )
    return select, trade, extra, log


def execution(d, probs, extra, ix, asks, future, paid):
    tables = {}
    require(np.isfinite(paid).all(), "unknown execution label")
    for k, values in probs.items():
        table = {}
        for unit in UNITS:
            p = values[ix]
            active, side, _ = intents(
                p,
                asks[ix],
                np.ones(len(ix), bool),
                unit=unit,
                extra=extra[ix, None] if k == "nested_cost" else 0,
            )
            for j, delay in enumerate(DELAYS):
                metrics = report(
                    active,
                    side,
                    d["event"][ix],
                    d["cut"][ix],
                    asks[ix],
                    future[ix, j],
                    paid,
                    np.full(len(ix), np.nan),
                    unit=unit,
                    detail=True,
                )
                # The inherited nine-comparison adjustment is not valid for this family.
                metrics.pop("family_interval", None)
                table[f"{unit}/{delay}"] = metrics
        tables[k] = table
    return tables


def game_tests(d, mask, models):
    _, g, n = np.unique(d["event"][mask], return_inverse=True, return_counts=True)
    draws = np.random.default_rng(20261213).multinomial(
        len(n), np.full(len(n), 1 / len(n)), size=20000
    )
    result = {}
    for ref in ("midpoint", "W1"):
        base = (models[ref][mask] - d["y"][mask]) ** 2
        out = {}
        adj = 0.025 / (2 * (len(models) - 1))
        for k, v in models.items():
            if k == ref:
                continue
            delta = (v[mask] - d["y"][mask]) ** 2 - base
            sums = np.bincount(g, weights=delta)
            boot = (draws @ sums) / (draws @ n)
            out[k] = dict(
                delta=float(delta.mean()),
                interval=np.quantile(boot, [0.025, 0.975]).tolist(),
                simultaneous=np.quantile(boot, [adj, 1 - adj]).tolist(),
            )
        result[ref] = out
    return result


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    rows, d, idx, pmfs, cut, actual = panel()
    ind, flags = sports(d)
    signal = imply(rows, idx, pmfs, cut, actual)
    models, log = price_models(d, signal, ind, flags)
    t = d["cut"]
    tight = (d["width"] <= 0.01 + 1e-10) & (d["age"] <= 120) & (d["age"] >= 0)
    outer = week_start(t) >= t.min() + 21 * DAY
    with np.load(".data/walkforward/props.npz") as frozen:
        require(
            np.array_equal(d["ticker"], frozen["ticker"])
            and np.allclose(models["W1"][outer], frozen["online_lag"][outer], atol=1e-12, rtol=0),
            "W1 mismatch",
        )
    original = previous()
    historical = delayed(original)
    keys = {k: i for i, k in enumerate(d["ticker"])}
    future = np.full((len(rows), 3, 2), np.nan)
    mapped = np.array([keys[k] for k in original["ticker"]])
    require(len(set(mapped)) == np.isfinite(d["y"]).sum(), "missing inner prices")
    future[mapped] = historical[:, :3]
    q = d["midpoint"]
    asks = np.column_stack((q + d["width"] / 2, 1 - q + d["width"] / 2))
    select, trade, extra, choices = nested(d, models, asks, future, tight, outer)
    models.update(nested_accuracy=select, nested_cost=trade)
    offers, prices, _, paid, _ = build()
    ix = np.array([keys[r[4]] for r in offers])
    require(
        set(ix) == set(np.flatnonzero(tight & outer)) and len(ix) == 5253, "economic population"
    )
    future[ix] = prices[:, :3]
    tables = execution(d, models, extra, ix, asks, future, paid)
    models.update(sports_old=d["own"], sports_new=ind)
    valid = outer & np.isfinite(d["y"])
    b = valid & tight
    require(b.sum() == 5209 and valid.sum() == 9933, "missing questions")
    np.savez(ROOT / "market.npz", ticker=d["ticker"], **models, extra=extra)
    result = dict(
        plan=checksum(HERE / "plan.md"),
        forecasts=checksum(ROOT / "market.npz"),
        trace=log,
        choices=choices,
        execution=tables,
        comparisons=game_tests(d, b, models),
        scores={},
    )
    for name, m in (
        ("tight", b),
        ("all", valid),
        ("changed", b & flags.any(axis=1)),
        ("stable", b & ~flags.any(axis=1)),
    ):
        result["scores"][name] = paired(
            d["event"][m],
            t[m],
            d["y"][m],
            {k: v[m] for k, v in models.items()},
            detail=name == "tight",
        )
    (ROOT / "market.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(result["scores"]["tight"]["brier"])
    for k, table in tables.items():
        print(k, [round(m["net"], 2) for m in table.values()])
    print([(c["accuracy"], c["cost"], c["hurdle"]) for c in choices])


if __name__ == "__main__":
    run()
