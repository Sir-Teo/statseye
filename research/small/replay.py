"""Replay short leagues from nothing, and score what was said before each game.

    python -m research.small.replay develop
    python -m research.small.replay test      # once, after plan.md was committed

Scoring begins after two results including a win, as in the app, and ends with the game that has
``LAST`` results before it. All games of a date are forecast from earlier dates only.
"""

import argparse
import random
from collections import defaultdict
from math import log
from statistics import mean

from research.small import data
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.league_blend import Blend
from statseye.starter import Starter, weight

LAST = 99
RANGES = (2, 19), (20, 99), (2, 99)
MODELS = "quick", "blend", "starter"


def outcome(margin):
    return 0 if margin > 0 else 2 if margin < 0 else 1


def replay(rows):
    """One row for each scored game: the results before it, each model's chances and what came.
    ``starter`` is what the app shows, with its share of Quick from 60 results on."""
    days, model, out = defaultdict(list), Starter(), []
    blend = Blend(sport="other")
    for r in rows:
        days[r["date"]].append(r)
    for day in league_days(days):
        n = model.prior
        if n > LAST:
            break
        if n >= 2 and n > blend.draws:
            for g in day.games:
                quick, _, mixed = blend.components(g.contest)
                share = weight(n)
                shown = [share * a + (1 - share) * b
                         for a, b in zip(model.forecast(g.contest), quick, strict=True)]  # fmt: skip
                out.append(dict(prior=n, came=outcome(g.margin), names=any_sport.names(g.contest),
                                quick=tuple(quick), blend=tuple(mixed), starter=tuple(shown)))  # fmt: skip
        model.learn_day(day.games)
        blend.learn_day(day.games)
    return out


def brier(p, came):
    """Half the squared error over home win, draw and away win."""
    return sum((x - (i == came)) ** 2 for i, x in enumerate(p)) / 2


def lost(p, came):
    return -log(max(p[came], 1e-9))


def picked(p, came):
    """One for the likeliest outcome, shared where several are as likely."""
    best = [i for i, x in enumerate(p) if x == max(p)]
    return (came in best) / len(best)


def interval(groups, seed=20270101, times=10_000):
    """95% of the mean over games when whole leagues are drawn again."""
    sums, rng, some = [(sum(g), len(g)) for g in groups if g], random.Random(seed), []
    for _ in range(times):
        drawn = rng.choices(sums, k=len(sums))
        some.append(sum(a for a, _ in drawn) / sum(b for _, b in drawn))
    some.sort()
    return some[int(times * 0.025)], some[int(times * 0.975)]


def report(leagues):
    """``leagues`` are lists of what :func:`replay` gives."""
    for low, high in RANGES:
        some = [[r for r in rows if low <= r["prior"] <= high] for rows in leagues]
        flat = [r for rows in some for r in rows]
        print(f"\n{low}-{high} earlier results, {len(flat)} games in {sum(map(bool, some))} leagues")
        for m in MODELS:
            print(f"  {m:8}", *(f"{name} {mean(f(r[m], r['came']) for r in flat):.{d}f}"
                                for name, f, d in (("half Brier", brier, 5), ("log loss", lost, 4),
                                                   ("picks", picked, 4))))  # fmt: skip
        for old in ("quick", "blend"):
            for name, f in (("half Brier", brier), ("log loss", lost)):
                gaps = [[f(r["starter"], r["came"]) - f(r[old], r["came"]) for r in g] for g in some]
                least, most = interval(gaps)
                average = mean(x for g in gaps for x in g)
                print(f"  starter less {old}, {name} {average:+.5f} [{least:+.5f}, {most:+.5f}]")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=("develop", "test"))
    half = parser.parse_args().half
    report([replay(x["games"]) for x in data.leagues() if x["half"] == half])


if __name__ == "__main__":
    main()
