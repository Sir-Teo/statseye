"""Reprice at a later minute and test the incremental rotation information."""

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.edge.execution import intents
from research.tight.analysis import fresh_cent

from .data import HERE, save
from .movement import infer, panel


def snapshot(d, minute):
    if minute == 0:
        q, width, _ = d["lead"][:, 2].T
        return np.column_stack((q, 1 - q)) + width[:, None] / 2
    return d["prices"][:, minute - 1]


def predict(d, minute, full, change, news):
    asks = snapshot(d, minute)
    valid = np.isfinite(asks).all(1) & (asks > 0).all(1) & (asks < 1).all(1)
    width = asks.sum(1) - 1
    q = (1 + asks[:, 0] - asks[:, 1]) / 2
    gap = full[valid] - q[valid]
    recent = np.nan_to_num(q[valid, None] - d["lead"][valid, :2, 0])
    x = np.column_stack((recent, gap, change[valid], (change * news)[valid]))
    z = np.column_stack((recent, gap - change[valid]))
    cut = d["cut"][valid]
    pred = dict(carry=q)
    for name, design in (("full", x), ("lagged", z)):
        p = np.full(len(q), np.nan)
        p[valid] = infer(cut + minute * 60, cut + 45000, q[valid], d["lead"][valid, 3, 0], design)
        pred[name] = p
    hurdle = intents(pred["full"], asks, valid)[0]
    return valid & (width <= 0.01 + 1e-12), pred, hurdle


def compare(d, m, p, hurdle):
    later = d["lead"][:, 3, 0]
    use = m & np.isfinite(later)
    move = later - p["carry"]
    active = use & (np.abs(move) > 1e-9) & (np.abs(p["full"] - p["carry"]) > 1e-9)
    right = int(np.sum((p["full"][active] - p["carry"][active]) * move[active] > 0))
    loss = {k: (v[use] - later[use]) ** 2 for k, v in p.items()}
    require(use.any(), "no prices")
    group, w = weeks(d["year"][use], d["cut"][use])
    sizes = w @ np.bincount(group)
    paired = {}
    for name in ("carry", "lagged"):
        delta = loss["full"] - loss[name]
        means = w @ np.bincount(group, weights=delta) / sizes
        paired[name] = dict(
            delta=delta.mean(), adjusted=np.quantile(means, [0.025 / 4, 1 - 0.025 / 4]).tolist()
        )
    return dict(
        n=int(m.sum()),
        observed=int(use.sum()),
        weeks=w.shape[1],
        signals=int(hurdle[m].sum()),
        right=right,
        directions=int(active.sum()),
        mse={k: v.mean() for k, v in loss.items()},
        paired=paired,
    )


def run():
    d, use, news, full, change, pin, quotes = panel()
    initial = use & news & fresh_cent(*d["lead"][:, 2, 1:].T)
    all_decisions = {j: predict(d, j, full, change, news) for j in (0, 1, 3, 5)}
    common = initial & np.logical_and.reduce([a[0] for a in all_decisions.values()])
    reports = {}
    for j, (valid, p, hurdle) in all_decisions.items():
        m = initial & valid
        masks = dict(
            pooled=m, common=common, prior=m & (d["year"] == 2026), partial=m & (d["year"] == 2027)
        )
        reports[str(j)] = {k: compare(d, a, p, hurdle) for k, a in masks.items()}
        for k, v in reports[str(j)].items():
            print(
                j,
                k,
                v["n"],
                v["right"],
                v["directions"],
                v["signals"],
                {s: round(b * 1e6, 3) for s, b in v["mse"].items()},
            )
    save(
        "latency",
        dict(plan=checksum(HERE / "latency.md"), predictions=pin, quotes=quotes, reports=reports),
    )


if __name__ == "__main__":
    run()
