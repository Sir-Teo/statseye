"""Score forecasts of the three German leagues, each alone and with the other two and the cup.

    python -m research.pokal.replay fetch       # the same games
    python -m research.pyramid.replay develop
    python -m research.pyramid.replay test      # once, after plan.md was committed

A game is told from earlier days of its season and the two before it. Settings are found at the start of the
season and again in January.

    own    that league alone, as the site has it
    with   the three leagues and the cup, and the division of each club in that season
    plain  the same without the division
"""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from research.europe.replay import interval
from research.pokal.replay import HALF, seasons
from research.small.replay import brier, lost, outcome, picked
from statseye import any_sport
from statseye.adapt import fit

LEAGUES = "bl1", "bl2", "bl3"
WAYS = "own", "with", "plain"


def season(given):
    """The chances that one way gives to each game of one league and season."""
    way, league, year, held = given
    rows = [
        g
        for y in range(year - 2, year + 1)
        for some in held[y]
        for g in some
        if way != "own" or g["competition"] == league
    ]
    if way != "with":
        rows = [{k: v for k, v in g.items() if "_league" not in k} for g in rows]
    rows.sort(key=lambda g: (g["date"], g["home"]))
    days = defaultdict(list)
    for row, g in zip(rows, any_sport.read(rows), strict=True):
        days[row["date"]].append((row, g))
    first = min(g["date"] for g in held[year][1] if g["competition"] == league)
    before = {
        s
        for y in (year - 2, year - 1)
        for g in held[y][1]
        if g["competition"] == league
        for s in (g["home"], g["away"])
    }
    looks, seen, model, out = [first, f"{year + 1}-01-15"], [], None, []
    for day in sorted(days):
        if looks and day >= looks[0]:
            model = fit(seen, about=league).model()
            looks.pop(0)
        for row, g in days[day]:
            if model and row["competition"] == league and row["season"] == str(year):
                f = model.forecast(g.contest)
                new = not {row["home"], row["away"]} <= before
                out.append(
                    (
                        (league, day, row["home"], row["away"]),
                        new,
                        (f.home, f.draw, f.away),
                        outcome(g.margin),
                    )
                )
        for _, g in days[day]:
            seen.append(g)
            if model:
                model.learn(g.contest, g.margin)
    return way, out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=HALF)
    years, every, held = HALF[parser.parse_args().half], seasons(), defaultdict(dict)
    work = [
        (w, k, y, {x: every[x] for x in range(y - 2, y + 1)})
        for w in reversed(WAYS)
        for k in LEAGUES
        for y in years
    ]
    with ProcessPoolExecutor(4) as pool:
        for way, out in pool.map(season, work):
            for key, new, p, came in out:
                held[key][way], held[key]["came"], held[key]["new"] = p, came, new
    parts = {"all": list(held), **{k: [x for x in held if x[0] == k] for k in LEAGUES},
             "a side that is new since two seasons": [x for x in held if held[x]["new"]],
             "no new side": [x for x in held if not held[x]["new"]],
             "August to October": [x for x in held if x[1][5:7] in ("07", "08", "09", "10")]}  # fmt: skip
    for title, keys in parts.items():
        print(f"{title}: {len(keys)} games")
        for w in WAYS:
            print(
                f"  {w:5}",
                *(
                    f"{mean(f(held[k][w], held[k]['came']) for k in keys):.5f}"
                    for f in (brier, lost, picked)
                ),
            )
        for a, b in (("with", "own"), ("with", "plain")):
            for name, f in (("half Brier", brier), ("log loss", lost)):
                weeks = defaultdict(list)
                for k in keys:
                    weeks[k[1][:7], int(k[1][8:]) // 8].append(
                        f(held[k][a], held[k]["came"]) - f(held[k][b], held[k]["came"])
                    )
                low, high = interval(list(weeks.values()))
                print(
                    f"    {a} less {b}, {name} {mean(x for w in weeks.values() for x in w):+.5f} [{low:+.5f}, {high:+.5f}]"
                )


if __name__ == "__main__":
    main()
