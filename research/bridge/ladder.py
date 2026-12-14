"""Home-margin survival curves and missing-aware leave-one-strike-out features."""

import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee
from research.flow.archive import OFFSETS
from research.flow.features import LEADS, mid, quotes, width
from research.walkforward.clock import monday
from statseye.nba_feeds import ET

from .meta import HERE, ROOT, winners


def load():
    pin = json.loads((HERE / "collection.json").read_text())
    for k, path in (
        ("plan", HERE / "ladder.md"),
        ("upstream", HERE / "archive2027.json"),
        ("panel", ROOT / "ladder.npz"),
        ("sources", ROOT / "ladder_sources.json"),
    ):
        require(checksum(path) == pin[k], "ladder drift " + k)
    d = winners()
    i = np.flatnonzero(d["year"] == 2027)
    with np.load(ROOT / "ladder.npz") as f:
        levels = f["level"].reshape(len(i), -1)
        g = f["index"].reshape(levels.shape)
        require(
            (g == i[:, None]).all() and (np.diff(levels, axis=1) > 0).all() and (levels != 0).all(),
            "strike order",
        )
        spread = f["bars"].reshape(*levels.shape, len(OFFSETS), 5)
        paid = np.where(
            levels < 0, 1 - f["paid"].reshape(levels.shape), f["paid"].reshape(levels.shape)
        )
        require((np.diff(paid, axis=1) <= 0).all(), "inconsistent settlement")
    dates = np.array([datetime.fromtimestamp(t + 1800, ET).date().isoformat() for t in d["cut"][i]])
    return dict(
        spread=spread,
        winner=d["bars"][i],
        cut=d["cut"][i],
        paid=paid,
        win=d["paid"][i],
        level=levels,
        date=dates,
    )


def neighbors(x, p):
    """Rows of increasing thresholds. Each estimate excludes the target quote."""
    require(x.shape == p.shape and (np.diff(x, axis=1) > 0).all(), "threshold order")
    valid = np.isfinite(p)
    n, m = p.shape
    idx = np.arange(m)
    left = np.maximum.accumulate(np.where(valid, idx, -1), axis=1)
    right = np.minimum.accumulate(np.where(valid, idx, m)[:, ::-1], axis=1)[:, ::-1]
    left = np.column_stack((np.full(n, -1), left[:, :-1]))
    right = np.column_stack((right[:, 1:], np.full(n, m)))
    good = (left >= 0) & (right < m)
    r = np.arange(n)[:, None]
    a, b = np.maximum(0, left), np.minimum(m - 1, right)
    dl = np.where(left >= 0, x - x[r, a], 0)
    dr = np.where(right < m, x[r, b] - x, 0)
    estimate = (dr * p[r, a] + dl * p[r, b]) / np.where(good, dl + dr, 1)
    # Positive signed conflict means harder strikes price above this one.
    floor = np.maximum.accumulate(np.where(valid, p, 0)[:, ::-1], axis=1)[:, ::-1]
    ceiling = np.minimum.accumulate(np.where(valid, p, 1), axis=1)
    return np.stack(
        [np.where(good, estimate - p, 0), ~good, dl, dr, floor - p, ceiling - p], axis=-1
    )


def snapshot(data, delay):
    prices, age = quotes(np.concatenate((data["spread"], data["winner"]), axis=1))
    game = np.repeat(np.arange(len(prices)), len(LEADS))
    lead = np.tile(LEADS, len(prices))
    grid = 30 - lead - int(OFFSETS[0])
    at = grid - delay
    asks = prices[game, :, at]
    start = mid(asks)
    now_age = age[game, :, at]
    future = mid(prices[game, :, grid + 5])
    exact = age[game, :, grid + 5] == 0
    movement = np.stack([start - mid(prices[game, :, at - j]) for j in (1, 5, 10)], axis=-1)
    win = start[:, -2:].mean(1)
    levels = np.column_stack((data["level"][game], np.zeros(len(game))))
    levels_ix = np.argsort(levels, axis=1)
    p = np.column_stack((start[:, :-2], win))
    rows = np.arange(len(p))[:, None]
    z = neighbors(levels[rows, levels_ix], p[rows, levels_ix])
    z = z[rows, np.argsort(levels_ix, axis=1)]
    acts = movement[:, :-2]
    counts = np.isfinite(acts).sum(1)
    sums = np.nansum(acts, axis=1)
    other = counts[:, None, :] - np.isfinite(acts)
    delta = (sums[:, None, :] - np.nan_to_num(acts)) / np.maximum(1, other)
    return dict(
        game=game,
        lead=lead,
        grid=grid,
        time=data["cut"][game] + (30 - lead) * 60,
        release=data["cut"][game] + 45000,
        date=data["date"][game],
        asks=asks,
        start=start,
        age=now_age,
        future=future,
        exact=exact,
        movement=movement,
        z=z,
        delta=delta,
        counts=counts,
        sums=sums,
    )


def task(d, s, winner):
    k = d["level"].shape[1]
    if winner:
        row = np.flatnonzero(np.isfinite(s["start"][:, -2:]).all(1))
        strike = np.full(len(row), k)
        ix = (row, slice(-2, None))
        linked = s["sums"][row] / np.maximum(1, s["counts"][row])
        bars = d["winner"][:, None]
        payoff = np.repeat(d["win"][:, None, None], 2, axis=2)
    else:
        row, strike = np.nonzero(np.isfinite(s["start"][:, :k]))
        ix = (row[:, None], strike[:, None])
        linked = np.column_stack(
            [s["delta"][row, strike], s["start"][row, -2:], s["movement"][row, -2:].mean(1)]
        )
        bars = d["spread"].reshape(-1, 1, 1, len(OFFSETS), 5)
        payoff = d["paid"].reshape(-1, 1, 1)
    g = s["game"][row]
    index = g if winner else g * k + strike
    age = s["age"][ix]
    asks = s["asks"][ix]
    y = s["future"][ix].mean(1)
    p = s["start"][ix]
    change = s["movement"][ix].reshape(len(g), -1)
    w = width(asks)
    x = np.column_stack([s["lead"][row], p, w, age, change, np.isnan(change)])
    if not winner:
        x = np.column_stack([x, d["level"][g, strike]])
    aux = np.column_stack([s["z"][row, strike], linked, np.isnan(linked)])
    z = np.column_stack(
        [x, aux, aux * (age.max(1) > 0)[:, None], aux * (w.max(1) > 0.01000001)[:, None]]
    )
    q = {key: s[key][row] for key in ("time", "lead", "grid", "game", "date", "release")}
    q.update(
        i=index,
        offers=asks[:, None],
        base=p.mean(1),
        future=y[:, None],
        tight=w.max(1) <= 0.01000001,
        exact=s["exact"][ix].all(1),
        own=np.nan_to_num(x),
        linked=np.nan_to_num(z),
        interp=aux[:, 0],
        first=d["cut"].min() + 1800,
    )
    return q, dict(bars=bars, paid=payoff)


def conflicts(d, s):
    # Easier YES plus harder NO has minimum normal-settlement payout of one.
    use = monday(s["time"]) >= d["cut"].min() + 1800 + 14 * 86400
    asks = s["asks"][use, :-2]
    a, b = np.triu_indices(asks.shape[1], 1)
    left, right = asks[:, a, 0], asks[:, b, 1]
    cost = left + right
    net = cost + fee(left) + fee(right)
    i, j = np.nonzero(net < 1 - 1e-9)
    g, t = s["game"][use][i], s["grid"][use][i] + 1
    u = d["spread"][g, a[j], t, 0]
    v = d["spread"][g, b[j], t, 1]
    matched = (u <= left[i, j] + 1e-9) & (v <= right[i, j] + 1e-9)
    return dict(
        pairs=int(np.isfinite(cost).sum()),
        raw=int((cost < 1 - 1e-9).sum()),
        after_fees=len(i),
        same_limits=int(matched.sum()),
        games=len(np.unique(g[matched])),
    )
