"""W59 and W60. Same locked signal, different delayed entry filters."""

import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import winners
from research.edge.execution import fee
from research.flow.archive import SEEN, VOL
from research.flow.features import mid, quotes, width
from research.margins.market import BASE, archive, orders
from research.margins.model import fit
from research.walkforward.clock import monday
from research.walkforward.longrun import sample
from research.winners.strength import spread_release
from statseye.core import canonical, digest
from statseye.nba_feeds import ET

from .archive import WINDOW, population
from .market import grade_books, invert, over
from .replay import HERE, ROOT, save

LAGS = (1, 3, 5)


def load(prior):
    if not prior:
        all_data, law, _, n = archive()
        d = {k: v[:n] for k, v in all_data.items()}
        d["spread"] = d["spread"][:, :, WINDOW]
        d["winner"] = d["winner"][:, :, WINDOW]
        return d, law
    path = ROOT / "prior.npz"
    pin = json.loads((ROOT / "archive.json").read_text())
    rows = population()
    require(
        pin["collector"] == checksum(HERE / "archive.py")
        and pin["rules"] == checksum(HERE / "replication.md")
        and pin["selection"] == digest(canonical(rows))
        and checksum(path) == pin["panel"]
        and checksum(ROOT / "sources.json") == pin["raw"],
        "earlier import drift",
    )
    w = winners()
    use = w["year"] == 2026
    ids = w["event"][use]
    cut = w["cut"][use]
    g = sample()
    old = (g["year"] < 2026) & (spread_release(g) < cut.min())
    law = fit(BASE, g["spread"][old], g["margin"][old])
    lookup = {e: i for i, e in enumerate(g["event"])}
    ix = np.array([lookup[e] for e in ids])
    y = g["margin"][ix]
    require(
        np.array_equal(g["cut"][ix], cut) and np.array_equal(w["paid"][use], y > 0),
        "calendar mismatch",
    )
    with np.load(path) as f:
        i = f["index"]
        require(
            len(i) == len(rows)
            and np.all(np.diff(i) >= 0)
            and np.array_equal(i, [r[1] for r in rows])
            and np.array_equal(f["level"], [r[2] for r in rows])
            and np.array_equal(f["ticker"], [r[3] for r in rows])
            and np.array_equal(f["paid"], y[i] > f["level"]),
            "wrong earlier market",
        )
        n = np.bincount(i, minlength=len(ids))
        j = np.arange(len(i)) - np.repeat(n.cumsum() - n, n)
        spread = np.full((len(ids), n.max(), 10, 5), np.nan)
        spread[..., SEEN] = 0
        level = np.ones((len(ids), n.max())) * 0.5
        spread[i, j] = f["bars"]
        level[i, j] = f["level"]
    days = np.array([datetime.fromtimestamp(t + 1800, ET).date().isoformat() for t in cut])
    return dict(
        cut=cut,
        event=ids,
        winner=w["bars"][use][:, :, WINDOW],
        spread=spread,
        level=level,
        paid=(y[:, None] > level).astype(float),
        date=days,
        margin=y,
    ), law


def scales(d, law):
    path = ROOT / "nba.npz"
    require(
        checksum(path) == json.loads((HERE / "nba.json").read_text())["panel"], "scale file drift"
    )
    with np.load(path) as f:
        lookup = {e: i for i, e in enumerate(f["event"])}
        i = np.array([lookup[k] for k in d["event"]])
        require(
            np.array_equal(f["cut"][i], d["cut"]) and np.array_equal(f["y"][i], d["margin"]),
            "wrong calendar",
        )
        return law.scale * f["full"][i] / f["expanding"][i]


def bounds(days, signal, returns):
    _, index = np.unique(days, return_inverse=True)
    n = index.max() + 1
    totals = np.column_stack([np.bincount(index, weights=v) for v in (signal, returns)])
    rng = np.random.default_rng(59060)
    draws = rng.multinomial(n, np.full(n, 1 / n), size=10000) @ totals
    active = draws[:, 0] > 0
    require(active.all(), "empty resample")
    ratio = draws[:, 1] / draws[:, 0]
    a = 0.025 / 6
    return dict(
        mean=float(returns.sum() / signal.sum()),
        interval=np.quantile(ratio, [a, 1 - a]).tolist(),
        excluding_best_day=float(returns.sum() - totals[:, 1].max()),
        positive_days=int((totals[:, 1] > 0).sum()),
        negative_days=int((totals[:, 1] < 0).sum()),
    )


def paths(d, price, prediction):
    signal, route, side = orders(prediction, price)
    i = np.arange(len(signal))
    limit = price[i, route, side]
    label = d["paid"][i, route]
    payout = np.where(side == 0, label, 1 - label)
    cents = np.rint(100 * (payout - limit - fee(limit)))
    value = np.where(signal, cents, 0.0)
    masks = {}
    volumes = {}
    for lag in LAGS:
        bar = d["spread"][i, route, 4 + lag]
        ask = bar[i, side]
        masks[lag] = signal & (bar[:, SEEN] == 1) & (ask > 0) & (ask <= limit + 1e-10)
        volumes[lag] = masks[lag] & (bar[:, VOL] > 0)
    return signal, route, side, limit, value, masks, volumes


def economic(d, price, prediction):
    active, route, side, limit, value, match, volume = paths(d, price, prediction)
    i = np.arange(len(active))
    common = match[1] & match[3] & match[5]
    cent = width(price)[i, route] <= 0.01000001
    days = d["date"]

    def total(mask):
        return dict(n=int(mask.sum()), net_cents=int(value[mask].sum()))

    groups = {
        "low": limit < 0.25,
        "middle": (limit >= 0.25) & (limit < 0.75),
        "high": limit >= 0.75,
        "over": side == 0,
        "under": side == 1,
        "cent": cent,
    }
    week = monday(d["cut"]).astype(int)
    results = {}
    for lag in LAGS:
        yes = match[lag]
        missed = active & ~yes
        net = np.where(yes, value, 0.0)
        absent = value[missed]
        adverse = net.sum() + 0.25 * absent.sum() + 0.25 * np.minimum(absent, 0.0).sum()
        results[str(lag)] = dict(
            observed=total(yes),
            volume=total(volume[lag]),
            missed=total(missed),
            bootstrap=bounds(days, active, net),
            adverse_cents=float(adverse),
            groups={k: total(v & yes) for k, v in groups.items()},
            weeks={str(t): total((week == t) & yes) for t in np.unique(week)},
        )
    return dict(
        signals=total(active),
        common=total(common),
        delays=results,
        passed=bool(
            total(common)["net_cents"] > 0
            and all(
                r["bootstrap"]["interval"][0] > 0
                and r["bootstrap"]["excluding_best_day"] > 0
                and r["volume"]["net_cents"] > 0
                for r in results.values()
            )
        ),
    )


def forecast(d, law, size, delay):
    price = quotes(d["spread"][:, :, : 5 - delay])[0][:, :, -1]
    w = mid(quotes(d["winner"][:, :, : 5 - delay])[0][:, :, -1]).mean(1)
    predictions = {
        k: over(invert(law, w, s), d["level"]) for k, s in (("anchor", law.scale), ("full", size))
    }
    return price, predictions


def run(prior=False):
    d, law = load(prior)
    size = scales(d, law)
    result = {}
    for delay in (0, 1):
        price, q = forecast(d, law, size, delay)
        raw = mid(price)
        pnl = economic(d, price, q["full"])
        scores = {
            k: grade_books(q, d["paid"], raw, v, d["date"], "full")
            for k, v in (("all", np.isfinite(raw)), ("cent", width(price) <= 0.01000001))
        }
        if not prior:
            old = json.loads((HERE / "market.json").read_text())["anchored"][str(delay)]
            for j, r in pnl["delays"].items():
                for flag, mode in enumerate(("observed", "volume")):
                    a = old["entry"]["full"][f"{j}m_vol{flag}"]
                    require(
                        pnl["signals"]["n"] == a["signals"]
                        and r[mode] == dict(n=a["observed"], net_cents=a["net"]),
                        "W57 drift",
                    )
            require(scores["all"] == old["spreads"]["all"], "W57 book alignment")
        result[str(delay)] = dict(scores=scores, pnl=pnl)
        print(delay, pnl["signals"], pnl["common"], pnl["passed"])
        for k, v in pnl["delays"].items():
            print(k, v["bootstrap"], v["groups"], v["missed"], v["adverse_cents"])
    save(
        "earlier" if prior else "stress",
        dict(
            protocol=checksum(HERE / "replication.md"),
            events=len(size),
            results=result,
            passed=all(r["pnl"]["passed"] for r in result.values()),
        ),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--prior", action="store_true")
    run(parser.parse_args().prior)
