"""Score forecasts of European cup games with and without what the clubs did in their own leagues.

    python -m research.europe.replay develop
    python -m research.europe.replay test      # once, after plan.md was committed

Every cup game of a season is told from earlier days of that season and the two before it. Settings are found
at the start of the season and again in January, as the app finds them anew each time.

    own    the games of that cup alone, as the site has it
    all    all three cups
    land   the same, and each club's country
    home   the same, and the games of the clubs' leagues
    late   as ``home``, but this season only England, Germany and the Netherlands have any league games.
           Only ``stale`` scores it: it was added after the test, as the site's sources stood so in January 2027
"""

import argparse
import os
import random
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from research.europe.data import unified
from research.small.replay import brier, lost, outcome, picked
from statseye import any_sport
from statseye.adapt import fit

HALF = {"develop": (2016, 2018, 2020, 2022, 2024), "test": (2015, 2017, 2019, 2021, 2023, 2025)}
HALF["stale"] = HALF["develop"]
WAYS = "own", "all", "land", "home"
FRESH = "ENG", "GER", "NED"


def season(given):
    """The chances that one way gives to each cup game of one season."""
    way, year, cup, seasons = given
    rows = []
    for y in range(year - 2, year + 1):
        cups, homes = seasons[y]
        rows += [g for g in cups if way != "own" or g["cup"] == cup] + (
            homes
            if way == "home" or (way == "late" and y < year)
            else [g for g in homes if g["home_league"] in FRESH]
            if way == "late"
            else []
        )
    if way in ("own", "all"):
        rows = [{k: v for k, v in g.items() if "league" not in k} for g in rows]
    rows.sort(key=lambda g: (g["date"], g["home"]))
    days = defaultdict(list)
    for row, g in zip(rows, any_sport.read(rows), strict=True):
        days[row["date"]].append((row, g))
    first = min(g["date"] for g in seasons[year][0])
    looks, seen, model, out = [first, f"{year + 1}-01-15"], [], None, []
    for day in sorted(days):
        if looks and day >= looks[0]:
            model = fit(seen, about="Europe").model()
            looks.pop(0)
        for row, g in days[day]:
            if model and row["competition"] == "Europe" and (way != "own" or row["cup"] == cup):
                f = model.forecast(g.contest)
                out.append(
                    (
                        (day, row["home"], row["away"]),
                        row["cup"],
                        (f.home, f.draw, f.away),
                        outcome(g.margin),
                    )
                )
        for _, g in days[day]:
            seen.append(g)
            if model:
                model.learn(g.contest, g.margin)
    return way, year, out


def interval(groups, seed=20270103, times=10_000):
    """95% of the mean over games when match weeks are drawn again."""
    sums, rng = [(sum(g), len(g)) for g in groups], random.Random(seed)
    some = []
    for _ in range(times):
        drawn = rng.choices(sums, k=len(sums))
        some.append(sum(a for a, _ in drawn) / sum(b for _, b in drawn))
    some.sort()
    return some[int(times * 0.025)], some[int(times * 0.975)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=HALF)
    half = parser.parse_args().half
    years, seasons, held = HALF[half], unified(), defaultdict(dict)
    ways = ("own", "land", "home", "late") if half == "stale" else WAYS
    work = []
    for y in years:
        kept = {k: seasons[k] for k in range(y - 2, y + 1)}
        had = {
            g["cup"] for g in kept[y - 1][0]
        }  # A cup without a past is no fair game for ``own``.
        work += [
            (w, y, c, kept)
            for w in ways
            for c in (sorted({g["cup"] for g in kept[y][0]} & had) if w == "own" else ["cl"])
        ]
    with ProcessPoolExecutor(min(4, os.cpu_count())) as pool:
        for way, _, out in pool.map(
            season, sorted(work, key=lambda x: x[0] not in ("home", "late"))
        ):
            for key, cup, p, came in out:
                held[key][way], held[key]["came"], held[key]["cup"] = p, came, cup
    rows = [dict(v, key=k) for k, v in sorted(held.items()) if all(w in v for w in ways)]
    for cup in (None, *sorted({r["cup"] for r in rows})):
        some = [r for r in rows if cup in (None, r["cup"])]
        print(f"{cup or 'all'}: {len(some)} games of {len(held)}")
        for w in ways:
            print(
                f"  {w:5}",
                *(f"{mean(f(r[w], r['came']) for r in some):.5f}" for f in (brier, lost, picked)),
            )
    pairs = ("home", "own"), ("home", "land"), ("land", "own"), ("land", "all"), ("all", "own")
    if half == "stale":
        pairs = ("late", "own"), ("late", "land"), ("late", "home")
    for a, b in pairs:
        for name, f in (("half Brier", brier), ("log loss", lost)):
            weeks = defaultdict(list)
            for r in rows:
                weeks[r["key"][0][:7], int(r["key"][0][8:]) // 8].append(
                    f(r[a], r["came"]) - f(r[b], r["came"])
                )
            low, high = interval(list(weeks.values()))
            print(
                f"  {a} less {b}, {name} {mean(x for w in weeks.values() for x in w):+.5f} [{low:+.5f}, {high:+.5f}]"
            )


if __name__ == "__main__":
    main()
