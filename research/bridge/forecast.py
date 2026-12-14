"""Learn five-minute changes in one market from its own and a related price path."""

import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS
from research.flow.features import LEADS, mid, quotes, width
from research.walkforward.clock import Ridge, monday
from statseye.nba_feeds import ET

from .meta import HERE, ROOT, winners


def panel(year, paired):
    spec = json.loads((HERE / f"archive{year}.json").read_text())
    for k, path in (
        ("plan", HERE / "plan.md"),
        ("coverage", HERE / "coverage.md"),
        ("winners", HERE.parent / "flow/archive.json"),
        ("meta", HERE / "meta.json"),
        ("panel", ROOT / f"panel{year}.npz"),
        ("sources", ROOT / f"sources{year}.json"),
    ):
        require(checksum(path) == spec[k], "source drift " + k)
    d = winners()
    with np.load(ROOT / f"panel{year}.npz") as f:
        ii = f["idx"]
        # Shape is game, instrument, route, time, field. W7 already inverted away winner.
        b = np.stack((d["bars"][ii], f["spread"]), axis=1)
        paid = np.stack((np.column_stack((d["paid"][ii], 1 - d["paid"][ii])), f["payout"]), axis=1)
        present = f["keys"] != ""
    # For W37 express both sides in home units. For W38 compare each in team units.
    k = int(paired)
    b[:, k, 1, :, :2] = b[:, k, 1, :, :2][..., ::-1].copy()
    b[:, k, 1, :, 2] = 1 - b[:, k, 1, :, 2]
    if paired:
        paid[:, :, 1] = 1 - paid[:, :, 1]
        active = present.all(1)
        b = b[active]
        paid = paid[active]
        game = ii[active]
    else:
        game = np.repeat(ii, 2)[present.ravel()]
        b = b.transpose(0, 2, 1, 3, 4)[present][:, :, None]
        paid = paid.transpose(0, 2, 1)[present][:, :, None]
    cut = d["cut"][game]
    dates = np.array([datetime.fromtimestamp(t + 1800, ET).date().isoformat() for t in cut])
    require(np.isfinite(paid).all(), "unsettled contracts")
    return dict(bars=b, paid=paid, game=game, cut=cut, date=dates, paired=paired)


def inputs(bars):
    n, m, r, t, f = bars.shape
    quote, age = quotes(bars.reshape((n, m * r, t, f)))
    return quote.reshape(n, m, r, t, 2), age.reshape(n, m, r, t)


def questions(data, delay):
    require(delay in (0, 1), "latency")
    quote, age = inputs(data["bars"])
    n = len(quote)
    i = np.repeat(np.arange(n), len(LEADS))
    lead = np.tile(LEADS, n)
    grid = 30 - lead - int(OFFSETS[0])
    at = grid - delay
    keep = np.isfinite(quote[i, :, :, at]).all(axis=(1, 2, 3))
    i, lead, grid, at = (a[keep] for a in (i, lead, grid, at))
    start = quote[i, :, :, at]
    now = mid(start)
    prev = np.stack([mid(quote[i, :, :, at - j]) for j in (1, 5, 10)], axis=-1)
    actual = mid(quote[i, :, :, grid + 5]).mean(axis=2)
    require((grid + 5 < len(OFFSETS)).all() and (at >= 10).all(), "outside clock")
    return dict(
        i=i,
        game=data["game"][i],
        lead=lead,
        grid=grid,
        offers=start,
        now=now,
        past=prev,
        age=age[i, :, :, at],
        width=width(start),
        base=now.mean(2),
        future=actual,
        time=data["cut"][i] + (30 - lead) * 60,
        release=data["cut"][i] + 45000,
        date=data["date"][i],
        scheduled=len(keep),
        first=int(data["cut"].min() + 1800),
    )


def design(q, target, flip=False):
    now, prev, age, w = (q[k] for k in ("now", "past", "age", "width"))
    if flip:
        now, prev = 1 - now[:, :, ::-1], 1 - prev[:, :, ::-1, :]
        age, w = age[:, :, ::-1], w[:, :, ::-1]
    change = now[:, :, :, None] - prev

    def own(k):
        return np.column_stack(
            [
                q["lead"],
                now[:, k],
                age[:, k],
                w[:, k],
                np.nan_to_num(change[:, k]).reshape(len(now), -1),
                np.isnan(change[:, k]).reshape(len(now), -1),
            ]
        )

    original = own(target)
    other = 1 - target
    gap = now[:, other].mean(1) - now[:, target].mean(1)
    expanded = np.column_stack([original, own(other)[:, 1:], gap])
    return {"own": original, "linked": expanded}


def predict(q, target, paired):
    week = monday(q["time"])
    eligible = week >= q["first"] + 14 * 86400
    base = q["base"][:, target]
    y = q["future"][:, target] - base
    mat = design(q, target)
    flipped = design(q, target, True) if paired else None
    pred = {k: np.full_like(base, np.nan) for k in mat}
    audit = {}
    for t in np.unique(week[eligible]):
        test = week == t
        fit = (q["release"] <= t) & np.isfinite(y)
        require(
            fit.any() and not np.intersect1d(q["game"][fit], q["game"][test]).size,
            "empty history or overlapping game",
        )
        audit[str(t)] = dict(
            n=int(fit.sum()),
            games=len(np.unique(q["game"][fit])),
            released=int(q["release"][fit].max()),
            first=int(q["time"][test].min()),
        )
        for name, x in mat.items():
            model = Ridge(x.shape[1], 1, lam=500)
            model.add(x[fit], y[fit, None])
            if paired:
                xx = flipped[name]
                model.add(xx[fit], -y[fit, None])
                delta = (model.predict(x[test]) - model.predict(xx[test]))[:, 0] / 2
            else:
                delta = model.predict(x[test])[:, 0]
            pred[name][test] = base[test] + np.clip(delta, -0.05, 0.05)
    other = q["base"][:, 1 - target]
    signal = (
        other - base if paired else np.nan_to_num(other - q["past"][:, 1 - target, :, 1].mean(1))
    )
    pred["fixed"] = base + 0.10 * signal
    pred["carry"] = base
    for k, v in pred.items():
        require(np.isfinite(v[eligible]).all(), "invalid forecast")
        pred[k] = np.where(eligible, np.clip(v, 0, 1), np.nan)
    return eligible, pred, audit
