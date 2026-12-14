"""W149–150. One signal set. Separate price visibility from the assumed debit."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents, one_per_game
from research.flow.features import quotes
from research.linked.data import interval
from research.liquidity.source import panel
from research.uncertainty import execution as game

from .books import HERE, ROOT
from .transport import later

LAGS = (1, 3, 5)


def alternatives(start, age, bars, lag):
    require(bars.shape[1] >= lag and lag > 0 and (age >= 0).all(), "unknown initial age")
    quote = start.copy()
    elapsed = age.copy()
    for b in bars[:, :lag].transpose(1, 0, 2):
        refreshed = b[:, 4] == 1
        quote = np.where(refreshed[:, None], b[:, :2], quote)
        elapsed = np.where(refreshed, 0, elapsed + 1)
    valid = np.isfinite(quote).all(1)
    return {
        key: np.where((valid & mask)[:, None], quote, np.nan)
        for key, mask in (
            ("exact", elapsed == 0),
            ("short", elapsed <= 2),
            ("carry", elapsed <= 2 + bars.shape[1]),
        )
    }


def simulate(dates, start, age, bars, side, label, stale=0, *, game_book=False):
    n = len(side)
    require(n > 0 and np.isfinite(start).all() and np.isfinite(label).all(), "bad decisions")
    idx = np.arange(n)
    limit = start[idx, side]
    out = {}
    days, index = np.unique(dates, return_inverse=True)
    m = len(days)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)
    for lag in LAGS:
        row = {}
        for key, prices in alternatives(start, age, bars, lag + stale).items():
            price = prices[idx, side]
            selected = price <= limit + 1e-9
            debit = limit if game_book else price
            pnl = np.where(selected, label - debit - fee(debit), 0.0)
            if key == "exact":
                ref = pnl
                base = selected
            require(not (base & ~selected).any(), "lost exact match")
            gain = pnl - ref
            row[key] = dict(
                n=n,
                matches=int(selected.sum()),
                net=float(pnl.sum()),
                mean=float(pnl.mean()),
                at_limit=float((label - limit - fee(limit))[selected].sum()),
                added=int((selected & ~base).sum()),
                change=float(gain.sum()),
                interval=interval(draws @ np.bincount(index, weights=gain), 12 if game_book else 6),
            )
        out[str(lag)] = row
    return out


def spreads(earlier):
    d, law = game.load(earlier)
    pin = game.HERE / ("earlier.json" if earlier else "stress.json")
    ref = json.loads(pin.read_text())["results"]
    result = {}
    for latency in (0, 1):
        price, p = game.forecast(d, law, game.scales(d, law), latency)
        active, route, s, _, _, _, _ = game.paths(d, price, p["full"])
        ix = np.flatnonzero(active)
        j = route[ix]
        age = quotes(d["spread"][:, :, : 5 - latency])[1][ix, j, -1]
        label = d["paid"][ix, j]
        out = simulate(
            d["date"][ix],
            price[ix, j],
            age,
            d["spread"][ix, j, 5 - latency :],
            s[ix],
            np.where(s[ix], 1 - label, label),
            latency,
            game_book=True,
        )
        baseline = ref[str(latency)]["pnl"]
        for lag, row in out.items():
            old = baseline["delays"][lag]["observed"]
            r = row["exact"]
            require(
                r["n"] == baseline["signals"]["n"]
                and r["matches"] == old["n"]
                and abs(r["net"] * 100 - old["net_cents"]) < 1e-7,
                "W59–60 drift",
            )
        result[str(latency)] = out
    return dict(source=checksum(pin), results=result)


def props():
    d = panel()
    p = d["payout_W24"]
    active, side, edge = intents(p, d["ask"], np.ones(len(p), bool))
    result = {}
    pin = HERE.parent / "signals/timing.json"
    original = json.loads(pin.read_text())["simulation"]
    for k, keep in (("all", active), ("one", one_per_game(active, edge, d["event"]))):
        label = np.where(side[keep], 1 - d["paid"][keep], d["paid"][keep])
        out = simulate(
            d["date"][keep], d["ask"][keep], d["age"][keep], later(d)[keep], side[keep], label
        )
        if k == "all":
            for lag, row in out.items():
                old = original["W24/" + lag + "/exact"]
                r = row["exact"]
                require(
                    r["n"] == old["signals"]
                    and r["matches"] == old["matched"]
                    and abs(r["net"] - old["net"]) < 1e-10,
                    "W104 drift",
                )
        result[k] = out
    return dict(source=checksum(pin), results=result)


def run():
    result = dict(prior=spreads(True), recent=spreads(False), props=props())
    write(ROOT / "limits.json", dict(plan=checksum(HERE / "limits.md"), results=result))
    for name, study in result.items():
        for k, v in study["results"].items():
            print(
                name,
                k,
                [[f"{r['matches']} @ {r['net']:.2f}" for r in row.values()] for row in v.values()],
            )


if __name__ == "__main__":
    run()
