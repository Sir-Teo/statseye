"""Score the forecasts of whole seasons that are learned from three seasons and from seven.

    python -m research.history.season      # once, after season-plan.md was committed

Each season is played out from 1 November and from 1 January, as the site does it.
"""

import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from statseye.gui import answer

from .replay import LEAGUES, seasons

YEARS = range(2018, 2026)
WAYS = 3, 7


def table(rows):
    """The sides from the first to the last, by points, goal difference and goals, with their points."""
    had = {}
    for r in rows:
        x, y = int(r["home_score"]), int(r["away_score"])
        for side, a, b in ((r["home"], x, y), (r["away"], y, x)):
            p, d, g = had.get(side, (0, 0, 0))
            had[side] = p + 3 * (a > b) + (a == b), d + a - b, g + a
    return sorted(had, key=lambda s: had[s], reverse=True), {s: v[0] for s, v in had.items()}


def told(given):
    """Of one way, season and day: the error of the places, of the title and of the points."""
    way, league, year, day, rows = given
    now = [r for r in rows if r["season"] == str(year)]
    order, points = table(now)
    given = [r if r["date"] < day else r | dict(home_score="", away_score="") for r in rows]
    end, n = answer.rest(given).end("3-1-0")["teams"], len(order)
    places = [
        sum((sum(t["places"][:k]) - (order.index(t["name"]) < k)) ** 2 for k in range(1, n)) / (n - 1) for t in end
    ]
    return (league, year, day[5:]), way, (
        mean(places), sum((t["places"][0] - (t["name"] == order[0])) ** 2 for t in end) / 2,
        mean(abs(t["mean"] - points[t["name"]]) for t in end))  # fmt: skip


def whole(rows):
    """Everybody played everybody twice. A season that was stopped has no end to be scored by."""
    sides = {r["home"] for r in rows} | {r["away"] for r in rows}
    return len(rows) == len(sides) * (len(sides) - 1)


def main():
    every, work, held = seasons(), [], {}
    for k in LEAGUES:
        for y in YEARS:
            if (k, y) in every and whole(every[k, y]) and {(k, y - 1), (k, y - 2), (k, y - 3)} <= every.keys():
                work += [(w, k, y, day, [r for x in range(y - w + 1, y + 1) for r in every.get((k, x), ())])
                         for w in WAYS for day in (f"{y}-11-01", f"{y + 1}-01-01")]  # fmt: skip
    with ProcessPoolExecutor(4) as pool:
        for key, way, x in pool.map(told, work):
            held.setdefault(key, {})[way] = x
    rng = random.Random(20270102)
    for title, keys in {"both days": list(held), "1 November": [k for k in held if k[2] == "11-01"],
                        "1 January": [k for k in held if k[2] == "01-01"]}.items():  # fmt: skip
        print(f"{title}: {len(keys)} forecasts of {len({k[:2] for k in keys})} seasons")
        for i, name in enumerate(("places, ranked probability score", "title, half Brier", "points, mean error")):
            by = {}
            for k in keys:
                by.setdefault(k[:2], []).append(held[k][7][i] - held[k][3][i])
            groups = list(by.values())
            drawn = sorted(mean(x for g in rng.choices(groups, k=len(groups)) for x in g) for _ in range(10_000))
            a, b = (mean(held[k][w][i] for k in keys) for w in WAYS)
            print(f"  {name}: three {a:.5f}, seven {b:.5f}, {b - a:+.5f} [{drawn[250]:+.5f}, {drawn[9750]:+.5f}]")


if __name__ == "__main__":
    main()
