"""W172–174. Compare same-player revisions and stress quote carry assumptions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.flow.features import mid
from research.linked.data import interval, resample
from research.participation.data import archive
from research.participation.fit import panel

from .archive import HERE, ROOT
from .execution import DELAYS, issue
from .grade import paired
from .payout import revisions, saved
from .quotes import decision, inputs

LEADS = (25, 20, 16, 15, 14, 12, 10)


def carry(asks, bars):
    """Forward fill through absent bars only. A one-sided bar clears both sides."""
    out = np.empty_like(bars[:, :, :2])
    last = asks
    for j in range(bars.shape[1]):
        last = np.where(bars[:, j, 4:5] == 1, bars[:, j, :2], last)
        out[:, j] = last
    return out


def hierarchy(d, values):
    """One vote per statistic within player, player within game, and game."""

    def avg(ids, x):
        return np.bincount(ids, weights=x) / np.bincount(ids)

    g, indices, game = np.unique(d["event"], return_index=True, return_inverse=True)
    pid = np.unique(d["pid"], return_inverse=True)[1]
    players, p = np.unique(np.column_stack((game, pid)), axis=0, return_inverse=True)
    stat = np.unique(d["stat"], return_inverse=True)[1]
    stats, s = np.unique(np.column_stack((p, stat)), axis=0, return_inverse=True)

    def collapse(x):
        return avg(players[:, 0], avg(stats[:, 0], avg(s, x)))

    return dict(event=g, cut=d["cut"][indices], **{k: collapse(v) for k, v in values.items()})


def summarize(d, target, mask):
    select = mask & np.isfinite(target)
    if not select.any():
        return dict(n=int(mask.sum()), scored=0)
    sub = {k: d[k][select] for k in ("event", "pid", "cut", "stat")}
    delta = revisions(d)[0][select]
    move = target[select] - d["midpoint"][select]
    shift = np.clip(delta, -0.08, 0.08)
    x = hierarchy(
        sub,
        dict(
            signed=np.sign(delta) * move,
            raw=move**2,
            error=(move - shift) ** 2 - move**2,
            model=abs(delta),
        ),
    )
    result = dict(
        n=int(mask.sum()),
        scored=int(select.sum()),
        games=len(x["cut"]),
        **{k: x[k].mean() for k in ("signed", "raw", "error", "model")},
    )
    for group, draws, n in resample(x, lambda z: (z["signed"], z["error"])):
        result[group] = dict(
            clusters=n,
            signed=interval(draws[:, 0] / len(x["cut"]), len(LEADS)),
            error=interval(draws[:, 1] / len(x["cut"]), len(LEADS)),
        )
    return result


def check_publication(tab):
    history, _ = archive(panel())
    out = {}
    for name in ("own", "mate"):
        ix = tab[name]
        event, where = np.unique(tab["event"][ix], return_index=True)
        for e, t in zip(event, tab["t30"][ix][where], strict=True):
            require(
                [ts - t for ts, _ in history[e] if t < ts <= t + 900] == [900],
                "unexpected intermediate report",
            )
        out[name] = len(event)
    return out


def timing(data, tab, bars):
    summary = {}
    for mode in ("exact", "carried"):
        cohort = np.ones(len(tab["ticker"]), bool)
        series = {}
        for h, d in data.items():
            path = bars[d["index"], 31 - h :]
            target = mid(path[:, -1]) if mode == "exact" else mid(carry(d["ask"], path)[:, -1])
            observed = np.zeros(len(cohort), bool)
            observed[d["index"]] = np.isfinite(target)
            cohort &= observed
            series[h] = target
        summary[mode] = {}
        for h, d in data.items():
            target = series[h]
            masks = dict(
                mate=d["mate"],
                own=d["own"],
                other=d["known"] & ~(d["mate"] | d["own"]),
                common_mate=cohort[d["index"]] & d["mate"],
            )
            summary[mode][str(h)] = {k: summarize(d, target, m) for k, m in masks.items()}
    return summary


def motion(d, path):
    pin = json.loads((HERE / "movement.json").read_text())
    file = ROOT / "motion.npz"
    require(checksum(file) == pin["file"], "motion price drift")
    y = mid(path[:, 4])
    with np.load(file) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        loss = {k: (f[k] - y) ** 2 for k in ("midpoint", "ladder", "combined", "W24")}
    return paired(d, loss, [("combined", k) for k in ("ladder", "W24", "midpoint")])


def economics(d, path):
    p, _ = saved(d, 14)
    primary = json.loads((HERE / "execution.json").read_text())["results"]["14"]["passed"]
    pnl = {}
    results = {}
    split = np.median(np.unique(d["cut"]))
    first = d["cut"] <= split
    i = np.arange(len(first))
    for name, v in p.items():
        choice = issue(d, v)
        side = choice["side"]
        limit = d["ask"][i, side]
        payout = np.where(side, 1 - d["paid"], d["paid"])
        for h in DELAYS:
            price = path[i, h - 1, side]
            ok = choice["take"] & (price <= limit + 1e-9)
            for label, cost in [("observed", price), ("limit", limit)]:
                key = f"{name}/{h}/{label}"
                values = pnl[key] = np.where(ok, payout - cost - fee(cost), 0)
                results[key] = dict(
                    signals=int(choice["take"].sum()),
                    matched=int(ok.sum()),
                    net=values.sum(),
                    first=values[first].sum(),
                    second=values[~first].sum(),
                )
    tab = dict(event=d["event"], cut=d["cut"], **pnl)
    passed = primary.copy()
    for group, draws, _ in resample(tab, lambda z: (z[k] for k in pnl)):
        for key, v in zip(pnl, draws.T, strict=True):
            r = results[key]
            r[group] = interval(v, len(pnl))
            passed[key.split("/")[0]] &= bool(min(r[group][0], r["first"], r["second"]) > 0)
    return dict(family=len(pnl), passed=passed, results=results)


def run():
    tab, a, bars = inputs()
    pub = check_publication(tab)
    data = {h: decision(a, tab, bars, h)[0] for h in LEADS}
    report = timing(data, tab, bars)
    d = data[14]
    future = carry(d["ask"], bars[d["index"], 17:])
    marks = motion(d, future)
    stress = economics(d, future)
    write(
        ROOT / "response.json",
        dict(
            plan=checksum(HERE / "response.md"),
            execution=checksum(HERE / "execution.json"),
            movement=checksum(HERE / "movement.json"),
            publication=pub,
            timing=report,
            motion=marks,
            stress=stress,
        ),
    )
    print(pub, marks, stress["passed"])


if __name__ == "__main__":
    run()
