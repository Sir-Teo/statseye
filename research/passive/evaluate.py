"""Counterfactual one-contract maker bids. Historical transactions never prove fills."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.edge.execution import fee

from .archive import HERE, ROOT, save
from .tape import CONTRACT, DOLLAR, SECOND

DELAYS = (1, 3, 5)
QUEUES = {"first": 0, "main": 100, "deep": 1000, "through": None}


def inputs():
    report = json.loads((ROOT / "tape.json").read_text())
    require(
        checksum(ROOT / "tape.npz") == report["file"]
        and checksum(ROOT / "archive.json") == report["archive"]
        and checksum(HERE / "plan.md") == json.loads((ROOT / "archive.json").read_text())["plan"],
        "drift",
    )
    return dict(np.load(ROOT / "tape.npz"))


def volume(a, side, limit, start, end):
    """Size sold to this outcome at the limit or through it, in hundredths."""
    require(0 < limit < DOLLAR and start < end and side in (0, 1), "invalid bid")
    m = (a[:, 0] > start * SECOND) & (a[:, 0] < end * SECOND) & (a[:, 3] != side)
    price = a[m, 1] if not side else DOLLAR - a[m, 1]
    qty = a[m, 2]
    return qty[price == limit].sum(), qty[price < limit].sum()


def matched(at, through, ahead):
    if ahead is None:
        return through >= CONTRACT
    return np.maximum(at - ahead * CONTRACT, 0) + through >= CONTRACT


def offers(asks):
    width = asks.sum(axis=1) - 1
    valid = (
        np.isfinite(asks).all(1)
        & (asks > 0).all(1)
        & (asks < 1).all(1)
        & (width > 1e-10)
        & (width <= 0.01 + 1e-10)
    )
    bids = (1 - asks[:, ::-1]) * DOLLAR
    require(np.all(np.abs(bids[valid] - np.rint(bids[valid])) < 1e-6), "off tick")
    return valid, np.rint(np.where(valid[:, None], bids, 0)).astype(np.int64)


def execution(d, delay, *, latency=0, duration=300, additional=None):
    start = delay * 60 + latency
    end = delay * 60 + duration
    require(0 <= latency < duration and end <= 1500, "invalid order lifetime")
    require(1 <= delay <= 25, "decision clock")
    valid, limit = offers(d["bars"][:, delay - 1, :2])
    n = len(valid)
    sizes = np.zeros((n, 2, 2), dtype=np.int64)
    for i in np.flatnonzero(valid):
        lo, hi = d["offsets"][i : i + 2]
        tape = d["tape"][lo:hi]
        for s in (0, 1):
            sizes[i, s] = volume(tape, s, limit[i, s], start, end)
    queues = {**QUEUES, **(additional or {})}
    hits = {k: matched(sizes[:, :, 0], sizes[:, :, 1], q) for k, q in queues.items()}
    require(
        np.all(hits["through"] <= hits["deep"])
        and np.all(hits["deep"] <= hits["main"])
        and np.all(hits["main"] <= hits["first"]),
        "queue monotonicity",
    )
    return valid, limit / DOLLAR, hits


def positions(d, eligible, bids, fill):
    """Compute both sides before looking up the side chosen by the earlier forecast."""
    q = d["lead"][:, 3, 0]
    paid = d["paid"]
    require(
        np.isfinite(q).all() and np.isfinite(paid).all() and not fill[~eligible].any(), "unpriced"
    )
    later = np.column_stack((q, 1 - q))
    outcome = np.column_stack((paid, 1 - paid))
    maker = fee(bids, rate=0.0175, unit=DOLLAR)
    coarse = fee(bids, rate=0.0175, unit=100)
    return dict(
        fill=fill.astype(float),
        gross=fill * (later - bids),
        net=fill * (later - bids - maker),
        coarse=fill * (later - bids - coarse),
        settlement=fill * (outcome - bids - maker),
        unfilled_gross=(eligible[:, None] & ~fill) * (later - bids),
    )


def choose(values, side):
    return {k: a[np.arange(len(a)), side] for k, a in values.items()}


def mean(a, n):
    return float(a.sum() / n) if n else None


def stats(v, m):
    n = int(v["fill"][m].sum())
    return dict(
        matches=n,
        mark=mean(v["gross"][m], n),
        net_mark=mean(v["net"][m], n),
        gross_total=float(v["gross"][m].sum()),
        net_total=float(v["net"][m].sum()),
        coarse_total=float(v["coarse"][m].sum()),
        net_per_game=v["net"][m].mean(),
        settle_total=float(v["settlement"][m].sum()),
    )


def bands(d, values, m, comparisons=None):
    group, w = weeks(d["year"][m], d["cut"][m])
    counts = w @ np.bincount(group)
    reports = {}
    for k, v in values.items():
        z = v[m]
        draws = (w @ np.bincount(group, weights=z)) / counts
        tail = 0.025 / (comparisons or len(DELAYS))
        reports[k] = dict(
            per_game=z.mean(),
            interval=np.quantile(draws, [0.025, 0.975]).tolist(),
            simultaneous=np.quantile(draws, [tail, 1 - tail]).tolist(),
        )
    return dict(weeks=w.shape[1], comparisons=reports)


def score(d, delay):
    eligible, bids, hits = execution(d, delay)
    news = d["news"]
    groups = dict(
        news=news,
        prior=news & (d["year"] == 2026),
        partial=news & (d["year"] == 2027),
        remaining=~news,
    )
    clean = np.all(d["observed"] & (d["residual"] == 0), axis=1)
    if not clean.all():
        groups["verified"] = news & clean
    result = {}
    for name, fill in hits.items():
        v = positions(d, eligible, bids, fill)
        chosen = choose(v, d["side"])
        other = choose(v, 1 - d["side"])
        random = 0.5 * (chosen["net"] + other["net"])
        rows = {}
        for label, m in groups.items():
            if not m.any():
                continue
            s = stats(chosen, m)
            misses = int(eligible[m].sum()) - s["matches"]
            rows[label] = dict(
                games=int(m.sum()),
                eligible=int(eligible[m].sum()),
                chosen=s,
                opposite=stats(other, m),
                random_total=random[m].sum(),
                missed_mark=mean(chosen["unfilled_gross"][m], misses),
            )
        result[name] = rows
    v = positions(d, eligible, bids, hits["main"])
    c = choose(v, d["side"])
    other = choose(v, 1 - d["side"])
    result["uncertainty"] = bands(
        d,
        dict(
            net=c["net"],
            relative=0.5 * (c["net"] - other["net"]),
            gross=c["gross"],
            settlement=c["settlement"],
        ),
        news,
    )
    return result


def run():
    d = inputs()
    result = dict(plan=checksum(HERE / "plan.md"), source=checksum(ROOT / "tape.json"), delays={})
    for delay in DELAYS:
        r = score(d, delay)
        result["delays"][str(delay)] = r
        for k in QUEUES:
            a = r[k]["news"]
            c = a["chosen"]
            print(
                delay,
                k,
                a["eligible"],
                c["matches"],
                "gross, net, vs random, settlement",
                np.round(
                    [
                        c["gross_total"],
                        c["net_total"],
                        c["net_total"] - a["random_total"],
                        c["settle_total"],
                    ],
                    4,
                ),
            )
    save("evaluation", result)


if __name__ == "__main__":
    run()
