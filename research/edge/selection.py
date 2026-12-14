"""G3: P&L on the whole eligible book, including nonparticipants."""

import json

import numpy as np

from research.arena.data import require
from research.frontier.archive import Fetch
from research.frontier.grade import central
from research.tight.fetch import D1, previous

from .archive import delayed, prices, settlement
from .capture import ROOT
from .execution import fee, intents, one_per_game, report
from .models import week_start


def extra(keys):
    fetch = Fetch()
    fetch.folder = ROOT / "extra"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    found = {}
    # Group by cutoff. Request an exact minute, without forward filling.
    for t in sorted({r[5] for r in keys}):
        ticks = sorted(r[4] for r in keys if r[5] == t)
        for i in range(0, len(ticks), 90):
            selected = ticks[i : i + 90]
            for m in fetch.get(
                "/candlesticks",
                market_tickers=",".join(selected),
                start_ts=t,
                end_ts=t + 1500,
                period_interval=1,
            )["markets"]:
                ticker = m["market_ticker"]
                require(ticker in selected and ticker not in found, "unexpected extra market")
                found[ticker] = prices(m["candlesticks"], t)
    return found, fetch.hashes


def build():
    d = previous()
    fits = {
        m["start"]: m["constant"]
        for m in json.loads((ROOT / "results.json").read_text())["fits"]["trust"]
    }
    base = {ticker: i for i, ticker in enumerate(d["ticker"])}
    with np.load(D1 / "pmf.npz") as a:
        idx = {(g, p): i for i, (g, p) in enumerate(zip(a["event"], a["player"], strict=True))}
        pmf = {s: a["opportunity_" + s].astype(float) for s in ("pts", "ast", "reb", "pra", "fg3m")}
        cuts = a["cut"]
    rows = [
        r
        for r in central(json.loads((D1 / "quotes.json").read_text()))
        if week_start(r[5]) in fits and r[7] <= 0.01 + 1e-10 and r[8] <= 120 and (r[0], r[1]) in idx
    ]
    missing = [r for r in rows if r[4] not in base]
    extra_prices, hashes = extra(missing)
    original = delayed(d)
    next_asks = []
    preds = []
    for g, p, s, k, key, t, _, _w, _age, mid in rows:
        i = idx[g, p]
        require(cuts[i] == t, "wrong cutoff")
        prob = pmf[s][i, k:].sum() / pmf[s][i].sum()
        if key in base:
            j = base[key]
            require(
                abs(prob - d["opportunity"][j]) < 1e-8 and abs(d["midpoint"][j] - mid) < 1e-9,
                "prediction drift",
            )
            next_asks.append(original[j])
        else:
            next_asks.append(extra_prices.get(key, np.full((5, 2), np.nan)))
        preds.append([prob, mid + fits[week_start(t)] * (prob - mid)])
    require(len(rows) - len(missing) == 5209, "selection drift")
    actual = settlement(dict(ticker=[r[4] for r in rows]))
    return rows, np.array(next_asks), np.array(preds), actual, hashes


def run():
    rows, next_asks, p, actual, hashes = build()
    events = np.array([r[0] for r in rows])
    times = np.array([r[5] for r in rows])
    asks = np.array([[r[9] + r[7] / 2, 1 - r[9] + r[7] / 2] for r in rows])
    out = dict(
        n=len(rows),
        games=len(set(events)),
        nonbinary=int(sum((actual != 1) & (actual != 0))),
        hashes=hashes,
    )
    for k, pred in zip(("independent", "constant"), p.T, strict=True):
        out[k] = {}
        for unit in (100, 10000):
            signals, side, edge = intents(pred, asks, np.ones(len(rows), bool), unit=unit)
            one = one_per_game(signals, edge, events)
            stats = {}
            for label, history, limits, idx in [
                ("1", signals, asks, 0),
                ("3", signals, asks, 1),
                ("5", signals, asks, 2),
                ("one", one, asks, 0),
                ("cross", signals, next_asks[:, 0], 0),
            ]:
                r = report(
                    history,
                    side,
                    events,
                    times,
                    limits,
                    next_asks[:, idx],
                    actual,
                    np.full(len(rows), np.nan),
                    unit=unit,
                    detail=True,
                )
                price = next_asks[np.arange(len(rows)), idx, side]
                b = history & (price <= limits[np.arange(len(rows)), side] + 1e-9)
                profits = (np.where(side, 1 - actual, actual) - price - fee(price, unit=unit))[b]
                require(abs(profits.sum() - r["net"]) < 1e-8, "net mismatch")
                r["worst_90"] = float(np.sort(profits)[: int(0.9 * len(profits))].sum())
                stats[label] = r
            out[k][str(unit)] = stats
    return out


if __name__ == "__main__":
    result = run()
    (ROOT / "selection.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(result["n"], result["nonbinary"])
