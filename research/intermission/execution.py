"""W345–346. Fee-aware paper outcomes, by game and week across all opportunities."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.linked.data import interval, resample

from .archive import HERE, ROOT
from .market import attach, choose, pools

DELAYS = (1, 3, 5)
ARMS = ("quarter", "full")


def settled(d, pick, side, price):
    game = d["event"][pick]
    paid = np.where(side[pick], 1 - d["paid"][pick], d["paid"][pick])
    cost = price[pick]
    gross = paid - cost
    net = gross - fee(cost)
    # Independent cent rounding check.
    np.testing.assert_allclose(
        net, paid - np.ceil(100 * (cost + 0.07 * cost * (1 - cost)) - 1e-9) / 100, atol=1e-12
    )
    games, ix = np.unique(game, return_inverse=True)
    per = np.bincount(ix, weights=net)
    first = d["first"][pick]
    report = dict(
        matches=len(net),
        games=len(games),
        gross=float(gross.sum()),
        net=float(net.sum()),
        fees=float(fee(cost).sum()),
        first=float(net[first].sum()),
        last=float(net[~first].sum()),
        conflicts=int((d["paid"][pick] != d["actual"][pick]).sum()),
        without_best=float(net.sum() - per.max()) if len(net) else None,
    )
    v = np.zeros(len(pick))
    v[pick] = net
    return report, v


def outcomes(d, bars, take, side, h):
    j = np.arange(len(take))
    limit = bars[j, 3, side]
    close = bars[j, 3 + h, side]
    high = bars[j, 3 + h, 2 + side]
    active = take & (d["cut"] + 60 * h < d["after"])
    quoted = active & np.isfinite(close)
    possible = quoted & (close <= limit + 1e-9)
    ok = possible & (bars[:, 3 + h, 4] >= 1)
    strict = ok & np.isfinite(high) & (high <= limit + 1e-9)
    require(np.all(high[strict] >= close[strict] - 1e-9), "price range")
    r = dict(
        signals=int(take.sum()),
        signal_games=len(set(d["event"][take])),
        late=int((take & ~active).sum()),
        missing=int((active & ~quoted).sum()),
        worse=int((quoted & ~possible).sum()),
        no_volume=int((possible & ~ok).sum()),
        missing_extreme=int((ok & ~np.isfinite(high)).sum()),
    )
    r["close"], pnl = settled(d, ok, side, close)
    r["limit"], _ = settled(d, ok, side, limit)
    r["worst"], _ = settled(d, strict, side, high)
    return r, pnl


def test(d, bars, mask, primary):
    report = {}
    frame = dict(event=d["event"][mask], cut=d["cut"][mask])
    keys = []
    for key in ARMS:
        take, side, edge = intents(d[key], bars[:, 3, :2], mask)
        one = choose(d, take, -edge, player=True)
        require(len(set(d["participant"][one])) == one.sum(), "duplicate player-game")
        report[key] = {}
        for name, chosen in (("all", take), ("player", one)):
            out = {}
            for h in DELAYS:
                r, v = outcomes(d, bars, chosen, side, h)
                out[str(h)] = r
                if name == "player":
                    k = key + str(h)
                    keys.append(k)
                    frame[k] = v[mask]
            report[key][name] = out
    if primary:

        def metrics(tab):
            for k in keys:
                yield tab[k]

        for group, draws, n in resample(frame, metrics):
            for i, key in enumerate(keys):
                r = report[key[:-1]]["player"][key[-1]]["close"]
                r[group] = dict(n=n, interval=interval(draws[:, i], len(keys)))
    return report


def gate(market, stats, key):
    def positive(x):
        return x["games"] >= 2 and x["net"] > 0 and x["without_best"] > 0

    return (
        market["forecast_pass"][key]
        and all(
            positive(r[price])
            for mode in ("all", "player")
            for r in stats[key][mode].values()
            for price in ("close", "limit", "worst")
        )
        and all(
            r["close"][g]["interval"][0] > 0
            for r in stats[key]["player"].values()
            for g in ("game", "week")
        )
    )


def run():
    d, bars = attach()
    info = json.loads((HERE / "market.json").read_text())
    results = {}
    for name, mask in pools(d).items():
        check = name in ("book", "tight")
        r = test(d, bars, mask, check)
        if check:
            r["passed"] = {k: gate(info["results"][name], r, k) for k in ARMS}
        results[name] = r
        for k in ARMS:
            print(
                name,
                k,
                [
                    (v["signals"], v["close"]["matches"], round(v["close"]["net"], 2))
                    for v in r[k]["player"].values()
                ],
                flush=True,
            )
    write(ROOT / "execution.json", dict(source=checksum(HERE / "market.json"), results=results))


if __name__ == "__main__":
    run()
