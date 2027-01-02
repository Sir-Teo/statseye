"""Tell how often what is told of a season happens.

    python -m research.history.trust 2014 2017   # the seasons looked at first
    python -m research.history.trust 2018 2025   # once, after trust-plan.md was committed
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from statseye.gui import answer

from .replay import LEAGUES, seasons
from .season import table, whole

PARTS = (0.02, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99)


def told(given):
    """For each side: its chances to end first, in the first four and in the last three, whether it did, and whether its range held."""
    league, year, day, rows = given
    order, points = table([r for r in rows if r["season"] == str(year)])
    known = [r if r["date"] < day or r["season"] != str(year) else r | dict(home_score="", away_score="") for r in rows]
    out = []
    for t in answer.rest(known).end("3-1-0")["teams"]:
        p, at = t["places"], order.index(t["name"])
        out.append(((p[0], at == 0), (sum(p[:4]), at < 4), (sum(p[-3:]), at >= len(order) - 3),
                    t["low"] <= points[t["name"]] <= t["high"]))  # fmt: skip
    return (league, year), out


def main():
    first, last = map(int, sys.argv[1:])
    every, work = seasons(), []
    for k in LEAGUES:
        for y in range(first, last + 1):
            if (k, y) in every and whole(every[k, y]) and {(k, y - 1), (k, y - 2)} <= every.keys():
                rows = [r for x in range(y - 6, y + 1) for r in every.get((k, x), ())]
                work += [(k, y, d, rows) for d in (f"{y}-08-01", f"{y}-11-01", f"{y + 1}-01-01", f"{y + 1}-03-01")]
    with ProcessPoolExecutor(4) as pool:
        held = list(pool.map(told, work))
    sides = [s for _, out in held for s in out]
    print(f"{len({k for k, _ in held})} seasons, {len(held)} forecasts; the 80% range of the points held for {mean(s[3] for s in sides):.1%}")
    for i, name in enumerate(("first", "first four", "last three")):
        print(name)
        for low, high in zip(PARTS, PARTS[1:], strict=False):
            if some := [s[i] for s in sides if low <= s[i][0] < high]:
                print(f"  {low:.0%} to {high:.0%}: told {mean(p for p, _ in some):.1%}, happened {mean(h for _, h in some):.1%} of {len(some)}")


if __name__ == "__main__":
    main()
