"""Use the full pregame exit window and measure the cost of resetting queue priority."""

import numpy as np

from research.arena.data import checksum, require

from .archive import HERE, ROOT, save
from .evaluate import DELAYS, QUEUES, bands, execution, inputs
from .exit import models, report

POLICIES = ("long", "rest", "rejoin")


def close(start, policy, queue, windows):
    """Lock the first accepted price independently on each side, without future selection."""
    require(policy in POLICIES and 1 <= start < 25, "bad exit")
    if policy == "long":
        return windows[15, 10]
    n = len(windows[start, 1 if policy == "rejoin" else 25 - start][0])
    posted = np.zeros(n, bool)
    filled = np.zeros((n, 2), bool)
    price = np.zeros((n, 2))
    for j in range(start, 25):
        valid, bids, hits = windows[j, 1 if policy == "rejoin" else 25 - j]
        accept = valid[:, None] & ~filled & hits[queue]
        if policy == "rest":
            accept &= ~posted[:, None]
        price[accept] = bids[accept]
        filled |= accept
        posted |= valid
    return posted, price, {queue: filled}


def simulate(d, latency):
    windows = {}
    for j in range(min(DELAYS) + 5, 25):
        for length in sorted({1, 25 - j}):
            windows[j, length] = execution(d, j, latency=latency, duration=length * 60)
    news = d["news"]
    results = {}
    for delay in DELAYS:
        entry = execution(d, delay, latency=latency)
        r = {}
        for policy in POLICIES:
            scenarios = {}
            for queue in QUEUES if latency == 0 else ("main",):
                exit_ = close(delay + 5, policy, queue, windows)
                c, o = models(d, entry, exit_, queue)
                scenarios[queue] = report(c, news)
                if queue == "main" and not latency:
                    scenarios["opposite"] = report(o, news)
                    scenarios["remaining"] = report(c, ~news)
                    for year in (2026, 2027):
                        scenarios[str(year)] = report(c, news & (d["year"] == year))
                    for name, rate, unit in (("zero", 0.0, 10000), ("cent", 0.0175, 100)):
                        z, _ = models(d, entry, exit_, queue, rate, unit)
                        scenarios[name] = report(z, news)
                    scenarios["uncertainty"] = bands(
                        d,
                        dict(net=c["net"], relative=0.5 * (c["net"] - o["net"])),
                        news,
                        comparisons=len(DELAYS) * len(POLICIES),
                    )
            r[policy] = scenarios
            print(
                latency,
                delay,
                policy,
                scenarios["main"]["paired"],
                {k: round(a["net"], 4) for k, a in scenarios.items() if "net" in a},
            )
        results[str(delay)] = r
    return results


def run():
    d = inputs()
    save(
        "patience",
        dict(
            plan=checksum(HERE / "patience.md"),
            source=checksum(ROOT / "tape.json"),
            delays=simulate(d, 0),
            slower=simulate(d, 5),
        ),
    )


if __name__ == "__main__":
    run()
