"""G2: challenge joint forecasts on additional data and measure game sensitivity."""

import json
import os
from collections import defaultdict
from contextlib import closing

import numpy as np

from research.arena.data import require
from research.frontier.robustness import predict
from research.race.holdout import candles
from research.race.models import BUNDLE, training
from research.tight.fetch import previous

from .capture import ROOT, read_db
from .models import STATS, reconcile


def challenge(d, p):
    b = np.isfinite(p["conditional"]) & (d["width"] <= 0.01 + 1e-10) & (d["age"] <= 120)
    q, y, stat, e = (d[k][b] for k in ("midpoint", "y", "stat", "event"))
    delta = (p["joint"][b] - y) ** 2 - (q - y) ** 2
    groups, ids, n = np.unique(e, return_inverse=True, return_counts=True)
    total = np.bincount(ids, weights=delta)
    keep = np.argsort(total)[5:]
    m = len(groups)
    draws = np.random.default_rng(20261213).multinomial(m, np.full(m, 1 / m), size=10000)
    return dict(
        delta=float(delta.mean()),
        without_five=float(total[keep].sum() / n[keep].sum()),
        game_interval=np.quantile((draws @ total) / (draws @ n), [0.025, 0.975]).tolist(),
        stat={str(s): float(delta[stat == s].mean()) for s in np.unique(stat)},
    )


def joint_adjust(rows, pmfs, idx, corr):
    # Complete components before consulting minutes or labels.
    groups = defaultdict(dict)
    for r in rows:
        r["joint"] = r["mid"]
        if r["stat"] in STATS and r["width"] <= 0.05 + 1e-10 and 0 <= r["age"] <= 120:
            key = r["event"], r["player"]
            require(r["stat"] not in groups[key], "ambiguous component")
            groups[key][r["stat"]] = r
    sds = []
    for stat in STATS[:3]:
        prob = pmfs[stat].astype(float)
        prob /= prob.sum(1, keepdims=True)
        x = np.arange(prob.shape[1])
        sds.append(np.sqrt(np.maximum(prob @ (x * x) - (prob @ x) ** 2, 0.25)))
    sd = np.column_stack(sds)
    for key, g in groups.items():
        if key not in idx or len(g) != 4:
            continue
        line, q, w = [np.array([[g[s][k] for s in STATS]]) for k in ["line", "mid", "width"]]
        prices, _ = reconcile(line, q, w, sd[[idx[key]]], corr)
        for s, a in zip(STATS, prices[0], strict=True):
            g[s]["joint"] = float(a)


def brier(rows):
    r = [v for v in rows if v["width"] <= 0.01 + 1e-10 and 0 <= v["age"] <= 120 and "y" in v]
    return dict(
        n=len(r),
        games=len({v["event"] for v in r}),
        changed=sum(v["mid"] != v["joint"] for v in r),
        brier={
            k: float(np.mean([(v[k] - v["y"]) ** 2 for v in r]))
            for k in ("mid", "joint", "independent")
        }
        if r
        else {},
    )


def extra_rows():
    d = training()
    test = (d["year"] == 2027) & ~np.isfinite(d["margin"])
    os.environ["STATSEYE_OFFLINE"] = "1"
    quotes, _ = candles(d, test)
    b = test[d["pg"]]
    idx = {key: i for i, key in enumerate(zip(d["event"][d["pg"][b]], d["pids"][b], strict=True))}
    with np.load(BUNDLE / "opportunity-2027.npz") as a:
        models = predict(dict(a), d["px"][b])
    return quotes, idx, models


def dec12(corr):
    quotes, idx, models = extra_rows()
    with closing(read_db()) as db:
        labels = {
            e: json.loads(r)["value"]["players"]
            for e, r in db.execute(
                "select event,body from facts where kind='result' and source='nba-observed-v1' and available<='2026-12-13T17:30:00.000000Z' order by available"
            )
        }
    rows = [
        dict(
            event=e,
            player=p,
            stat=s,
            line=k - 0.5,
            mid=q,
            width=w,
            age=age,
            independent=float(models[s][idx[e, p], k:].sum()),
        )
        for e, p, s, k, _, _, _, w, age, q in quotes
        if (e, p) in idx
    ]
    joint_adjust(rows, models, idx, corr)
    for row in rows:
        player = labels[row["event"]].get(row["player"])
        if player and player["min"] > 0:
            row["y"] = int(player[row["stat"]] > row["line"])
    require(sum("y" in row for row in rows) == 508, "holdout identity")
    return brier(rows)


def correlation():
    return np.array(
        json.loads((ROOT / "results.json").read_text())["fits"]["corr"][-1]["correlation"]
    )


if __name__ == "__main__":
    d = previous()
    with np.load(ROOT / "forecasts.npz") as p:
        require(np.array_equal(p["ticker"], d["ticker"]), "forecast alignment")
        result = challenge(d, p)
    result["dec12"] = dec12(correlation())
    print(result)
    (ROOT / "validation.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
