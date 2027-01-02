"""The same question for the NFL: three seasons, as the site has it, or more.

    python -m research.history.nfl develop
    python -m research.history.nfl test      # once, after nfl-plan.md was committed

Scores are those of nflverse, as the site reads them. Play-offs are in them, and overtime counts.
"""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from research.europe.replay import interval
from research.freeze.matchday import NFL, _get
from research.small.replay import brier, lost, picked
from tools.leagues import nfl_games

from .replay import season

DATA = Path(".data/history/nfl.csv")
HALF = {"develop": range(2010, 2025, 2), "test": range(2009, 2026, 2)}
WAYS = 3, 5, 7, 10


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=HALF)
    years, held, every = HALF[parser.parse_args().what], defaultdict(dict), defaultdict(list)
    if not DATA.exists():
        DATA.parent.mkdir(parents=True, exist_ok=True)
        DATA.write_bytes(_get(NFL))
    for g in nfl_games(DATA.read_text("utf-8-sig"), 1999):
        if g.home_score != "":
            every[g.season].append(dict(date=g.date, season=str(g.season), home=g.home, away=g.away, home_score=str(g.home_score),
                                        away_score=str(g.away_score), neutral=str(g.neutral)))  # fmt: skip
    work = [(w, "nfl", y, [r for x in range(y - w + 1, y + 1) for r in every[x]]) for w in reversed(WAYS) for y in years]
    with ProcessPoolExecutor(4) as pool:
        for way, out in pool.map(season, work):
            for key, p, came in out:
                held[key][way], held[key]["came"] = p, came
    parts = {"all": list(held), "September and October": [k for k in held if k[2][5:7] in ("09", "10")],
             "the first half of the years": [k for k in held if k[1] < 2018], "the other half": [k for k in held if k[1] >= 2018]}  # fmt: skip
    for title, keys in parts.items():
        print(f"{title}: {len(keys)} games")
        for w in WAYS:
            print(f"  {w:2} seasons", *(f"{mean(f(held[k][w], held[k]['came']) for k in keys):.5f}" for f in (brier, lost, picked)))
        for w in WAYS[1:]:
            for name, f in (("half Brier", brier), ("log loss", lost)):
                weeks = defaultdict(list)
                for k in keys:
                    weeks[k[2][:7], int(k[2][8:]) // 8].append(f(held[k][w], held[k]["came"]) - f(held[k][3], held[k]["came"]))
                low, high = interval(list(weeks.values()))
                print(f"    {w} less 3, {name} {mean(x for v in weeks.values() for x in v):+.5f} [{low:+.5f}, {high:+.5f}]")


if __name__ == "__main__":
    main()
