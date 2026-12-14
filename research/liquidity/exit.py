"""W136. Track both legs and every unmatched position through settlement."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.data import interval

from .hurdle import forecasts
from .resting import maker, match, position, strategies
from .source import HERE, ROOT
from .tape import load


def close(entry, side, bids, exit_book, queue):
    valid, limits, hits = exit_book
    ix = np.arange(len(side))
    bought = entry["fill"]
    closed = bought & valid & hits[queue][ix, 1 - side]
    left = bought & ~closed
    cost = bids[ix, side]
    hedge = limits[ix, 1 - side]
    locked = 1 - cost - maker(cost) - hedge - maker(hedge)
    net = np.where(closed, locked, entry["net"])
    return net, dict(
        entered=int(bought.sum()),
        missing=int((bought & ~valid).sum()),
        closed=int(closed.sum()),
        remaining=int(left.sum()),
        locked=float(net[closed].sum()),
        residual=float(net[left].sum()),
        held=float(entry["net"].sum()),
        net=float(net.sum()),
    )


def run():
    d = load()
    f = forecasts(d)["sports"]
    dates, index = np.unique(d["date"], return_inverse=True)
    m = len(dates)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)

    def bounds(value):
        return interval(draws @ np.bincount(index, weights=value), 36)

    results = {}
    for latency in (0, 5):
        exits = {end: match(d, 5, latency, end=end) for end in (10, 15, 25)}
        for delay in (1, 3):
            valid, bids, hits = match(d, delay, latency)
            for name, side, use in strategies(d, f, bids):
                if name == "both_hurdles":
                    continue
                for queue in ("main",) if latency else ("main", "through"):
                    entry = position(d, delay, valid & use, side, bids, hits[queue])
                    prev = 0
                    for end, book in exits.items():
                        net, row = close(entry, side, bids, book, queue)
                        require(row["closed"] >= prev, "later deadline lost fills")
                        prev = row["closed"]
                        if not latency and queue == "main":
                            row["net_interval"] = bounds(net)
                            row["increment_interval"] = bounds(net - entry["net"])
                        results[f"{name}/{delay}/{end}/{latency}/{queue}"] = row
    require(len(results) == 54, "exit family")
    write(
        ROOT / "exit.json",
        dict(
            plan=checksum(HERE / "exit.md"),
            entries=checksum(HERE / "resting.json"),
            results=results,
        ),
    )
    print(len(results), "policies and stresses")


if __name__ == "__main__":
    run()
