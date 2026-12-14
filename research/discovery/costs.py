"""W417–419. A price forecast only becomes a signal after both costs."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.replication import market as previous

from .model import read
from .panel import HERE, ROOT, groups, load

POLICIES = ("own", "ladder", "half", "role", "quarter")
ENTRY = (1, 3)


def intend(ask, move, eligible):
    projected = ask + np.column_stack((move, -move))
    valid = ((projected > 0) & (projected < 1)).all(1)
    opposite = projected[:, ::-1]
    profit = 1 - ask - fee(ask) - opposite - fee(opposite)
    side = profit.argmax(1)
    edge = profit.max(1)
    return eligible & valid & (edge >= 0.01 - 1e-10), side, edge


def totals(d, match, net, cost):
    games, ids = np.unique(d["event"][match], return_inverse=True)
    sums = np.bincount(ids, weights=net[match])
    return dict(
        matches=int(match.sum()),
        games=len(games),
        net=net[match].sum(),
        fees=cost[match].sum(),
        gross=(net[match] + cost[match]).sum(),
        first=net[match & d["first"]].sum(),
        last=net[match & ~d["first"]].sum(),
        without_best=sums.sum() - sums.max() if len(sums) else None,
    )


def simulate(d, mask, side, h, hold=False):
    bars = d["bars"]
    idx = np.arange(len(mask))
    limit = bars[idx, 3, side]
    buy = bars[idx, 3 + h, side]
    sell = bars[idx, 8, 1 - side]
    entered = (
        mask & (buy <= limit + 1e-9) & (bars[:, 3 + h, 4] >= 1) & (d["cut"] + 60 * h < d["after"])
    )
    closed = entered & np.isfinite(sell) & (bars[:, 8, 4] >= 1) & (d["cut"] + 300 < d["after"])
    if hold:
        closed[:] = False
    payout = np.where(side, 1 - d["paid"], d["paid"])
    val = np.where(closed, 1 - sell, payout)
    report = dict(
        signals=int(mask.sum()),
        games=len(set(d["event"][mask])),
        matched=int(entered.sum()),
        exits=int(closed.sum()),
        held=int((entered & ~closed).sum()),
    )
    for name, cost in (("limit", limit), ("delayed", buy)):
        debit = fee(cost)
        keep = payout - cost - debit
        fees = debit + np.where(closed, fee(sell), 0)
        net = np.where(entered, val - cost - fees, 0)
        report[name] = totals(d, entered, net, fees)
        report[name]["hold"] = totals(d, entered, keep, debit)
        report[name]["round_trip"] = totals(d, closed, net, fees)
        np.testing.assert_allclose(
            net[entered & ~closed], keep[entered & ~closed], atol=1e-12, rtol=0
        )
    ref, _ = execution.outcomes(d, bars, mask, side, h)
    require(report["matched"] == ref["close"]["matches"], "lost match")
    np.testing.assert_allclose(
        report["delayed"]["hold"]["net"], ref["close"]["net"], atol=1e-10, rtol=0
    )
    return report, net


def evaluate(d, est, use, reference):
    q = revise(d["role"], d["market"], 0.25)
    asks = d["bars"][:, 3, :2]
    tab = {k: d[k][use] for k in ("event", "cut")}
    report = {}
    labels = {}
    for name in POLICIES:
        hold = name == "quarter"
        take, side, edge = intents(q, asks, use) if hold else intend(asks, est[name][:, 0], use)
        one = market.choose(d, take, -edge, player=True)
        result = report[name] = {}
        for group, selected in (("all", take), ("player", one)):
            item = result[group] = {}
            for h in ENTRY:
                r, net = simulate(d, selected, side, h, hold)
                r["expected"] = edge[selected].sum()
                if hold:
                    ref = reference[group][str(h)]
                    require(
                        ref["signals"] == r["signals"] and ref["close"]["matches"] == r["matched"],
                        "different W345 policy",
                    )
                    np.testing.assert_allclose(
                        ref["close"]["net"], r["delayed"]["net"], atol=1e-10, rtol=0
                    )
                item[str(h)] = r
                if group == "player":
                    key = name + str(h)
                    labels[key] = r["delayed"]
                    tab[key] = net[use]
    for group, draws, n in resample(tab, lambda frame: (frame[k] for k in labels)):
        for i, r in enumerate(labels.values()):
            r[group] = dict(n=n, interval=interval(draws[:, i], len(labels)))
    return report


def run():
    d = load()
    forecast = read(d, 5)["normal"]
    out = {}
    for key, recent in (("earlier", False), ("recent", True)):
        origin = market.HERE / "execution.json" if recent else previous.HERE / "historical.json"
        ref = json.loads(origin.read_text())["results"]
        year = out[key] = {}
        for name, mask in groups(d).items():
            if name not in ("tight", "book"):
                continue
            use = mask & (d["recent"] == recent)
            reference = (ref if recent else ref["paper"])[name]["quarter"]
            report = year[name] = evaluate(d, forecast, use, reference)
            print(
                key,
                name,
                [
                    (
                        k,
                        v["player"]["1"]["signals"],
                        [
                            (r["matched"], r["exits"], round(float(r["delayed"]["net"]), 2))
                            for r in v["player"].values()
                        ],
                    )
                    for k, v in report.items()
                ],
                flush=True,
            )
    write(ROOT / "costs.json", dict(source=checksum(HERE / "model.json"), results=out))


if __name__ == "__main__":
    run()
