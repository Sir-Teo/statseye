"""W44. Recover a single score distribution from related NBA markets."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge import ladder
from research.bridge.meta import HERE as W39
from research.bridge.meta import ROOT as CACHE
from research.bridge.meta import winners
from research.edge.execution import fee
from research.flow.archive import OFFSETS, SEEN, VOL
from research.flow.features import mid, quotes, width
from research.walkforward.longrun import sample
from research.winners.strength import spread_release
from statseye.margin import MarginLaw

from .model import ROOT, compare, density, fit, save

BASE = MarginLaw(13, 100, (0, 1))
DECISION = -int(OFFSETS[0])


def archive():
    g = sample()
    d = ladder.load()
    pair = winners()
    use = (g["year"] == 2027) & np.isfinite(g["ready"])
    ids = g["event"][use]
    require(
        np.array_equal(pair["event"][pair["year"] == 2027], ids)
        and np.array_equal(g["cut"][use], d["cut"]),
        "wrong games",
    )
    pins = json.loads((W39 / "extra.json").read_text())
    for k, path in (("games", "later_games.json"), ("panel", "later.npz")):
        require(checksum(CACHE / path) == pins[k], "later drift")
    later = json.loads((CACHE / "later_games.json").read_text())
    with np.load(CACHE / "later.npz") as f:
        require(
            np.array_equal(f["cut"], [v["tip"] - 1800 for v in later.values()])
            and min(f["cut"]) > max(d["cut"]),
            "later overlap",
        )
        d = {k: np.concatenate([v, f[k]]) for k, v in d.items()}
    d["event"] = np.r_[ids, list(later)]
    margin = np.r_[g["margin"][use], [v["margin"] for v in later.values()]]
    require(
        len(set(d["event"])) == len(margin)
        and np.array_equal(margin > 0, d["win"])
        and np.array_equal(margin[:, None] > d["level"], d["paid"]),
        "settlement mismatch",
    )
    d["margin"] = margin
    past = (g["year"] < 2027) & (spread_release(g) < min(d["cut"]))
    law = fit(BASE, g["spread"][past], g["margin"][past])
    return d, law, int(past.sum()), len(ids)


def infer(law, level, price, age):
    """First two books are duplicate winner routes in home terms."""
    n, m = level.shape
    require(
        price.shape == (n, m + 2, 2)
        and age.shape == price.shape[:2]
        and np.all(np.isfinite(level))
        and np.max(np.abs(level)) < law.bound,
        "book shape",
    )
    paired = np.isfinite(price).all(-1)
    require(
        np.all(paired[:, :2])
        and np.all((price[paired] > 0) & (price[paired] < 1))
        and np.all(width(price)[paired] >= -1e-9)
        and np.all(np.isin(age[paired], [0, 1, 2])),
        "invalid book",
    )
    p = mid(price)
    anchor = p[:, :2].mean(1)
    weights = np.where(paired, 1 / ((age + 1) * np.maximum(1, 100 * width(price)) ** 2), 0)[:, 2:]
    weights /= np.where(weights.sum(1, keepdims=True) > 0, weights.sum(1, keepdims=True), 1)
    grid = np.linspace(-40, 40, 1601)
    # Reverse cumulative probabilities give strict exceedance at every line.
    prob = density(law, grid)
    table = np.cumsum(prob[:, ::-1], axis=1)[:, ::-1].T
    win = table[law.bound + 1]
    require(np.all((anchor >= win[0]) & (anchor <= win[-1])), "anchor outside grid")
    result = {k: np.empty_like(p) for k in ("anchor", "spreads", "joint")}
    for i, lines in enumerate(level):
        surface = table[law.bound + 1 + np.floor(lines).astype(int)]
        target = np.nan_to_num(p[i, 2:])[:, None]
        loss = weights[i] @ ((surface - target) ** 2)
        loc = np.interp(anchor[i], win, grid)
        choices = dict(anchor=loc, spreads=loc, joint=loc)
        if paired[i, 2:].sum() >= 3:
            choices.update(
                spreads=grid[loss.argmin()], joint=grid[(loss + (win - anchor[i]) ** 2).argmin()]
            )
        for key, value in choices.items():
            j = min(np.searchsorted(grid, value, side="right") - 1, len(grid) - 2)
            a = (value - grid[j]) / (grid[j + 1] - grid[j])
            row = result[key][i]
            row[:2] = win[j] * (1 - a) + win[j + 1] * a
            row[2:] = surface[:, j] * (1 - a) + surface[:, j + 1] * a
    return result


def orders(prediction, price):
    good = np.isfinite(price).all(-1)
    edge = np.stack((prediction, 1 - prediction), -1) - price - fee(price)
    value = np.where(good[..., None], edge, -np.inf).reshape(len(price), -1)
    route, side = np.divmod(value.argmax(1), 2)
    return value.max(1) >= 0.01 - 1e-10, route, side


def execution(order, price, bars, paid, lag, volume, *, winner_routes=2):
    signal, route, side = order
    idx = np.arange(len(signal))
    limit = price[idx, route, side]
    bar = bars[idx, route, DECISION + lag]
    ask = bar[idx, side]
    keep = signal & (bar[:, SEEN] == 1) & (ask > 0) & (ask <= limit + 1e-10)
    if volume:
        keep &= bar[:, VOL] > 0
    net = np.where(side == 0, paid[idx, route], 1 - paid[idx, route]) - limit - fee(limit)
    cents = np.rint(100 * net[keep]).astype(int)
    return dict(
        signals=int(signal.sum()),
        observed=len(cents),
        winners=int((route[keep] < winner_routes).sum()),
        net=int(cents.sum()),
        excluding_best=int(cents.sum() - cents.max(initial=0)),
    )


def metrics(y, reference, models, mask, dates, primary=False):
    valid = mask.any(1)
    if not valid.any():
        return dict(games=0)

    def average(x):
        return np.where(mask, x, 0).sum(1)[valid] / mask.sum(1)[valid]

    scores = {}
    for key, p in dict(raw=reference, **models).items():
        brier = average((p - y) ** 2)
        log = average(-np.log(np.clip(np.where(y, p, 1 - p), 1e-12, 1)))
        scores[key] = dict(brier=float(brier.mean()), log=float(log.mean()))
        if primary and key == "joint":
            scores[key]["paired"] = compare(dates[valid], average((reference - y) ** 2), brier, 4)
    return dict(games=int(valid.sum()), books=int(mask.sum()), scores=scores)


def run():
    d, law, n, boundary = archive()
    bars = np.concatenate((d["winner"], d["spread"]), axis=1)
    paid = np.column_stack((d["win"], d["win"], d["paid"]))
    reports = {}
    ROOT.mkdir(parents=True, exist_ok=True)
    for delay in (0, 1):
        prices, ages = quotes(bars[:, :, : DECISION + 1 - delay])
        price, age = prices[:, :, -1], ages[:, :, -1]
        forecasts = infer(law, d["level"], price, age)
        forecasts["flat"] = infer(BASE, d["level"], price, age)["joint"]
        np.savez(ROOT / f"forecast{delay}.npz", event=d["event"], cut=d["cut"], **forecasts)
        order = orders(forecasts["joint"], price)
        r = {
            "execution": {
                f"{lag}m_vol{v}": execution(order, price, bars, paid, lag, v)
                for lag in (1, 3, 5)
                for v in (0, 1)
            }
        }
        for name, sl in (("winner", slice(0, 1)), ("spread", slice(2, None))):
            p = mid(price)[:, sl]
            w = width(price)[:, sl]
            models = {k: v[:, sl] for k, v in forecasts.items()}
            if name == "winner":
                models["home"] = p
                p = mid(price[:, :2]).mean(1, keepdims=True)
                w = width(price[:, :2]).max(1, keepdims=True)
            valid = np.isfinite(p)
            late = np.arange(len(p))[:, None] >= boundary
            masks = dict(
                all=valid,
                early=valid & ~late,
                later=valid & late,
                cent=valid & (w <= 0.01000001),
                central=valid & (np.abs(p - 0.5) <= 0.10000001),
            )
            r[name] = {
                k: metrics(paid[:, sl], p, models, v, d["date"], k == "all")
                for k, v in masks.items()
            }
            print(delay, name, r[name]["all"])
        print(r["execution"])
        reports[str(delay)] = r
    save("market", dict(training=n, weights=law.weights, reports=reports))


if __name__ == "__main__":
    run()
