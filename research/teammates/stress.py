"""W231–232. First qualifying order per event, with no second chances."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.lateprops.execution import DELAYS, issue
from research.lateprops.quotes import LEADS, execution_data, inputs
from research.linked.data import interval, resample
from research.possessions.market import tail

from .aggregate import forecast
from .peers import lookup, selected
from .roles import HERE, ROOT


def first(d):
    """Fix one order per event using only that event's earliest eligible slate."""
    take = np.flatnonzero(d["take"])
    order = np.lexsort((d["ticker"][take], -d["edge"][take], d["cut"][take]))
    chosen = np.zeros_like(d["take"])
    seen = set()
    for i in take[order]:
        if d["event"][i] not in seen:
            chosen[i] = True
            seen.add(d["event"][i])
    return chosen


def panel():
    d, models, _ = forecast()
    tab, a, bars = inputs()
    pos = lookup(d, tab)
    frames = []
    for h in LEADS:
        f, ix = selected(tab, a, bars, h, pos)
        v = {k: tail(models[k][0][ix], f["strike"]) for k in ("all", "combined")}
        p = np.clip(f["midpoint"] + np.clip(v["all"] - v["combined"], -0.08, 0.08), 0, 1)
        orders = issue(f, p)
        i = np.arange(len(ix))
        side = orders["side"]
        path = execution_data(f, bars, h)
        frames.append(
            dict(
                **{k: f[k] for k in ("event", "cut", "ticker")},
                **orders,
                lead=np.full(len(ix), h),
                actual=np.where(side, 1 - f["paid"], f["paid"]),
                limit=f["ask"][i, side],
                later=np.where(side, 1 - path["later"], path["later"]),
                price=path["close"][i, :, side],
                volume=path["volume"],
            )
        )
    return {k: np.concatenate([f[k] for f in frames]) for k in frames[0]}


def run():
    d = panel()
    ref = json.loads((HERE / "aggregate.json").read_text())["prices"]
    chosen = first(d)
    require(chosen.any() and chosen.sum() == len(set(d["event"][d["take"]])), "selection mismatch")
    shuffled = np.random.default_rng(231).permutation(len(chosen))
    np.testing.assert_array_equal(first({k: v[shuffled] for k, v in d.items()}), chosen[shuffled])
    reports = {}
    net = {}
    for lag in DELAYS:
        price = d["price"][:, lag - 1]
        ask = price <= d["limit"] + 1e-9
        volume = ask & (d["volume"][:, lag - 1] >= 1)
        for k, eligible, extra in (
            ("exact", ask, 0.0),
            ("volume", volume, 0.0),
            ("stress", volume, 0.01),
        ):
            cost = price + fee(price) + extra
            profit = d["actual"] - cost
            if k != "stress":
                for h in LEADS:
                    selected = (d["lead"] == h) & eligible & d["take"]
                    prior = ref[str(h)]["execution"]["outcomes"][f"revision/{lag}"][k]
                    require(
                        int(selected.sum()) == prior["matched"]
                        and abs(profit[selected].sum() - prior["net"]) < 1e-10,
                        "execution drift",
                    )
            key = f"{k}/{lag}"
            match = chosen & eligible
            net[key] = np.where(match, profit, 0.0)
            marks = match & np.isfinite(d["later"])
            reports[key] = dict(
                matched=int(match.sum()),
                marks=int(marks.sum()),
                mean_mark=float((d["later"] - cost)[marks].mean()) if marks.any() else None,
            )
    for k in ("exact", "volume", "stress"):
        key = k + "/mean"
        net[key] = np.mean([net[f"{k}/{lag}"] for lag in DELAYS], axis=0)
        reports[key] = {}
    for key, v in net.items():
        ordered = np.sort(v[chosen])[::-1]
        reports[key].update(
            net=v.sum(), without_best=ordered[1:].sum(), without_three=ordered[3:].sum()
        )
    frame = dict(event=d["event"], cut=d["cut"], **net)
    for group, draws, n in resample(frame, lambda part: (part[k] for k in net)):
        for k, v in zip(net, draws.T, strict=True):
            reports[k][group] = dict(n=n, interval=interval(v, len(net)))
    print(reports["volume/mean"], flush=True)
    write(
        ROOT / "stress.json",
        dict(
            plan=checksum(HERE / "stress.md"),
            source=checksum(HERE / "aggregate.json"),
            signals=int(d["take"].sum()),
            contracts=len(set(d["ticker"][d["take"]])),
            games=int(chosen.sum()),
            leads={str(h): int((chosen & (d["lead"] == h)).sum()) for h in LEADS},
            results=reports,
        ),
    )


if __name__ == "__main__":
    run()
