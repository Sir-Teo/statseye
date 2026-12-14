"""First actionable quote for each ticker. A failed order consumes that signal."""

import numpy as np

from research.arena.data import require
from research.dynamic.market import DELAYS, UNITS
from research.edge.execution import fee, intents

from .models import eligible, pos


def simulate(d, use, forecasts, delay, carry=False):
    i = np.flatnonzero(use)
    asks = d["asks"][i, pos(delay)]
    quotes = d["asks" if carry else "bars"]
    y = d["paid"][i]
    mark = np.where(eligible(d, 10)[i], d["mid"][i, pos(10)], np.nan)
    _, group = np.unique(d["event"][i], return_inverse=True)
    out = {}
    for model, p in forecasts.items():
        if model == "midpoint":
            continue
        table = {}
        for unit in UNITS:
            active, side, _ = intents(p[i], asks, np.ones(len(i), bool), unit=unit)
            limit = asks[np.arange(len(i)), side]
            for minute in DELAYS:
                price = quotes[i, pos(delay + minute), side]
                seen = active & np.isfinite(price)
                ok = seen & (price <= limit + 1e-9)
                cost = price + fee(price, unit=unit)
                net = np.where(ok, np.where(side, 1 - y, y) - cost, 0)
                marked = np.where(ok, np.where(side, 1 - mark, mark) - cost, 0)
                require(np.isfinite(net).all(), "unsettled match")
                games = np.bincount(group, weights=net)
                matched = int(ok.sum())
                row = dict(
                    signals=int(active.sum()),
                    seen=int(seen.sum()),
                    matched=matched,
                    games=len(np.unique(group[ok])),
                    net=round(float(net.sum()), 6),
                    marked_n=int(np.sum(ok & np.isfinite(mark))),
                    marked=round(float(np.nansum(marked)), 6),
                )
                if len(games) and matched:
                    row["omit_best"] = round(float(net.sum() - games.max()), 6)
                    row["debit"] = round(float(cost[ok].sum()), 6)
                    row["fractional"] = int(np.sum(ok & (y > 0) & (y < 1)))
                table[f"{unit}/{minute}"] = row
        out[model] = table
    return out


def uncertainty(d, use, p, delay):
    """Game-cluster inference on net dollars per decision, retaining misses as zero."""
    i = np.flatnonzero(use)
    if not len(i):
        return {}
    y = d["paid"][i]
    asks = d["asks"][i, pos(delay)]
    games, grp = np.unique(d["event"][i], return_inverse=True)
    if len(games) < 5:
        return {}
    n = np.bincount(grp)
    rng = np.random.default_rng(20261213)
    mult = rng.multinomial(len(games), np.full(len(games), 1 / len(games)), size=4000)
    denom = mult @ n
    rows = {}
    for unit in UNITS:
        active, side, _ = intents(p[i], asks, np.ones(len(i), bool), unit=unit)
        for minute in DELAYS:
            price = d["bars"][i, pos(delay + minute), side]
            ok = active & np.isfinite(price) & (price <= asks[np.arange(len(i)), side] + 1e-9)
            net = np.where(ok, np.where(side, 1 - y, y) - price - fee(price, unit=unit), 0)
            g = np.bincount(grp, weights=net)
            boot = (mult @ g) / denom
            rows[f"{unit}/{minute}"] = dict(
                per_decision=float(net.mean()),
                interval=np.quantile(boot, [0.025, 0.975]).tolist() if ok.any() else None,
            )
    return rows
