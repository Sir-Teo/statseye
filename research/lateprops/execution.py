"""W170. Delay, volume, and concentration tests on the same paper decisions."""

from datetime import UTC, datetime, timedelta

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents, one_per_game
from research.linked.data import interval, resample
from statseye.execution import Offers, PaperCosts

from .archive import HERE, ROOT
from .grade import influence
from .payout import ARMS, saved
from .quotes import LEADS, decision, execution_data, inputs

DELAYS = (1, 3, 5)


def issue(d, p):
    take, side, edge = intents(p, d["ask"], np.ones(len(p), bool))
    best = one_per_game(take, edge, d["event"])
    require((~best | take).all(), "invalid game filter")
    return dict(take=take, side=side, best=best, edge=edge)


def evaluate(d, path, s, h):
    i = np.arange(len(s["take"]))
    side = s["side"]
    price = path["close"][i, h - 1, side]
    limit = d["ask"][i, side]
    valid = np.isfinite(price)
    possible = valid & (price <= limit + 1e-9)
    active = possible & (path["volume"][:, h - 1] >= 1)
    actual = np.where(side, 1 - d["paid"], d["paid"])
    later = np.where(side, 1 - path["later"], path["later"])
    charged = fee(price)
    value = actual - price - charged
    close = later - price - charged
    reports = {}
    for name, select, mask in (
        ("volume", s["take"], active),
        ("exact", s["take"], possible),
        ("one", s["best"], active),
    ):
        matched = select & mask
        marked = matched & np.isfinite(close)
        game, inverse = np.unique(d["event"][matched], return_inverse=True)
        pnl = np.where(matched, value, 0.0)
        totals = np.bincount(inverse, weights=pnl[matched])
        by_side = {}
        for k, flag in (("yes", 0), ("no", 1)):
            on = matched & (side == flag)
            by_side[k] = dict(
                signals=int((select & (side == flag)).sum()),
                matched=int(on.sum()),
                net=pnl[on].sum(),
            )
        reports[name] = dict(
            signals=int(select.sum()),
            missing=int((select & ~valid).sum()),
            worse=int((select & valid & ~possible).sum()),
            inactive=int((select & possible & ~mask).sum()),
            matched=int(matched.sum()),
            games=len(game),
            gross=(actual - price)[matched].sum(),
            fees=charged[matched].sum(),
            net=pnl.sum(),
            without_best=pnl.sum() - totals.max() if len(game) else None,
            marks=int(marked.sum()),
            mean_mark=close[marked].mean() if marked.any() else None,
            sides=by_side,
        )
    return reports, np.where(active & s["take"], value, 0.0)


def verify(d, path, probability, s, profit):
    """Independently replay one-unit decisions and all delays via the public API."""
    costs = PaperCosts()
    for i, p in enumerate(probability):
        t = datetime.fromtimestamp(d["cut"][i], UTC)
        key = str(d["ticker"][i])
        offer = Offers(key, t - timedelta(minutes=int(d["age"][i])), *d["ask"][i])
        decision = costs.decide(offer, p, at=t, max_age=timedelta(minutes=2))
        require((decision is not None) == s["take"][i], "eligibility mismatch")
        if decision is None:
            continue
        require(
            decision.yes == (s["side"][i] == 0) and abs(decision.edge - s["edge"][i]) < 1e-10,
            "intent mismatch",
        )
        for lag in DELAYS:
            delay = timedelta(minutes=lag)
            prices = path["close"][i, lag - 1]
            volume = path["volume"][i, lag - 1]
            q = None
            if np.isfinite(prices).all():
                q = Offers(key, t + delay, *prices, float(volume) if np.isfinite(volume) else None)
            row = decision.observe(delay, q)
            price = path["close"][i, lag - 1, s["side"][i]]
            expected = "missing"
            if np.isfinite(price):
                expected = (
                    "worse"
                    if price > decision.limit + 1e-9
                    else ("matched" if volume >= 1 else "inactive")
                )
            require(row.status == expected, "execution classification mismatch")
            value = row.net(
                key, d["paid"][i], available_at=datetime.fromtimestamp(d["ready"][i], UTC)
            )
            require(abs((value or 0) - profit[lag][i]) < 1e-10, "profit mismatch")


def simulate(d, path, forecasts, tests, *, audit=True):
    outcomes = {}
    primary = {}
    for k, p in forecasts.items():
        s = issue(d, p)
        pnl = {}
        for h in DELAYS:
            key = f"{k}/{h}"
            row, values = evaluate(d, path, s, h)
            pnl[h] = values
            outcomes[key] = row
            primary[key] = values
        if audit:
            verify(d, path, p, s, pnl)
    family = len(primary)
    frame = dict(event=d["event"], cut=d["cut"], **primary)
    for group, draws, _ in resample(frame, lambda part: (part[k] for k in primary)):
        for k, v in zip(primary, draws.T, strict=True):
            outcomes[k]["volume"][group] = interval(v, family)
    gate = {}
    for k in forecasts:
        tests_k = tests[k + "_vs_midpoint"]
        passed = all(tests_k[g]["interval"][1] < 0 for g in ("game", "week"))
        for h in DELAYS:
            r = outcomes[f"{k}/{h}"]["volume"]
            passed &= bool(
                r["games"] and r["without_best"] > 0 and min(r[g][0] for g in ("game", "week")) > 0
            )
            if audit:
                r["weekly"] = influence(d, primary[f"{k}/{h}"])["weeks"]
        gate[k] = passed
    return dict(n=len(d["cut"]), family=family, passed=gate, outcomes=outcomes)


def run():
    tab, a, bars = inputs()
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        p, tests = saved(d, h)
        path = execution_data(d, bars, h)
        results[str(h)] = simulate(d, path, p, tests, audit=h == 14)
        print(h, results[str(h)]["passed"], flush=True)
        for k in ARMS:
            r = results[str(h)]["outcomes"][k + "/1"]["volume"]
            print(k, r["signals"], r["matched"], round(r["net"], 2))
    write(ROOT / "execution.json", dict(payout=checksum(HERE / "payout.json"), results=results))


if __name__ == "__main__":
    run()
