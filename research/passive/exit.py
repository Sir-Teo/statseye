"""Reprice the exit using opposing bids and asks, preserving all unmatched inventory."""

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee

from .archive import HERE, ROOT, save
from .evaluate import DELAYS, QUEUES, bands, choose, execution, inputs


def value(paid, asks, entry, fill, later, exit_hit, rate=0.0175, unit=10000):
    """Each column denotes the original outcome. The second leg buys its complement."""
    require(np.isfinite(paid).all() and np.all((paid == 0) | (paid == 1)), "nonbinary")
    opening = entry + fee(entry, rate=rate, unit=unit)
    closing = (later + fee(later, rate=rate, unit=unit))[:, ::-1]
    pair = fill & exit_hit[:, ::-1]
    observed = (
        np.isfinite(asks).all(1) & (asks > 0).all(1) & (asks < 1).all(1) & (asks.sum(1) >= 1 - 1e-9)
    )
    opposite = asks[:, ::-1]
    cross = 1 - opposite - fee(opposite, unit=unit)
    settlement = np.column_stack((paid, 1 - paid))
    fallback = np.where(observed[:, None], cross, settlement)
    proceeds = np.where(pair, 1 - closing, fallback)
    net = fill * (proceeds - opening)
    require(np.isfinite(net).all(), "missing realized value")
    return dict(
        entry=fill,
        paired=pair,
        crossed=fill & ~pair & observed[:, None],
        held=fill & ~pair & ~observed[:, None],
        net=net,
        cross_only=fill * (fallback - opening),
        settle_residual=fill * (np.where(pair, 1 - closing, settlement) - opening),
        paired_net=pair * (1 - closing - opening),
        residual_net=fill * ~pair * (fallback - opening),
    )


def report(v, m):
    def total(k):
        return v[k][m].sum()

    require(
        total("paired") + total("crossed") + total("held") == total("entry")
        and abs(total("net") - total("paired_net") - total("residual_net")) < 1e-8,
        "lost positions",
    )
    return dict(
        games=int(m.sum()),
        **{k: int(total(k)) if v[k].dtype == bool else float(total(k)) for k in v},
    )


def models(d, entry, exit_, queue, rate=0.0175, unit=10000):
    _, bids, orders = entry
    _, later, exits = exit_
    v = value(d["paid"], d["bars"][:, 24, :2], bids, orders[queue], later, exits[queue], rate, unit)
    return choose(v, d["side"]), choose(v, 1 - d["side"])


def run():
    d = inputs()
    m = d["news"]
    masks = dict(
        news=m, prior=m & (d["year"] == 2026), partial=m & (d["year"] == 2027), remaining=~m
    )
    exits = {s: execution(d, 15, latency=s) for s in (0, 1, 5)}
    result = {}
    for delay in DELAYS:
        entries = {s: execution(d, delay, latency=s) for s in (0, 1, 5)}
        r = {}
        for k in QUEUES:
            c, o = models(d, entries[0], exits[0], k)
            r[k] = {name: report(c, mask) for name, mask in masks.items()}
            r[k]["opposite"] = report(o, m)
            if k == "main":
                r["uncertainty"] = bands(
                    d,
                    dict(
                        net=c["net"],
                        relative=0.5 * (c["net"] - o["net"]),
                        cross_only=c["cross_only"],
                        settle_residual=c["settle_residual"],
                    ),
                    m,
                )
            print(
                delay,
                k,
                "paired, crossed, held, net, cross only, settle residual",
                np.round(
                    [
                        r[k]["news"][j]
                        for j in (
                            "paired",
                            "crossed",
                            "held",
                            "net",
                            "cross_only",
                            "settle_residual",
                        )
                    ],
                    4,
                ),
            )
        for k, rate, unit, s in (
            ("zero", 0.0, 10000, 0),
            ("cent", 0.0175, 100, 0),
            ("one_second", 0.0175, 10000, 1),
            ("five_seconds", 0.0175, 10000, 5),
        ):
            c, _ = models(d, entries[s], exits[s], "main", rate, unit)
            r[k] = report(c, m)
        result[str(delay)] = r
    save(
        "exit",
        dict(plan=checksum(HERE / "exit.md"), source=checksum(ROOT / "tape.json"), delays=result),
    )


if __name__ == "__main__":
    run()
