"""Paired evaluation of the venue histories of college teams and their opponents."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import fsum

import numpy as np

from statseye import any_sport
from statseye.adaptive import league_days
from statseye.football_ratings import CollegeRatings
from statseye.gui.history import _outcome
from statseye.league_blend import _clip

from .football import CUTOFF, YEARS, college
from .paired import Comparison
from .records import season_check
from .report import scores
from .sports import VERSIONS


class Trial(CollegeRatings):
    def __init__(self):
        super().__init__()
        self.played = Counter()
        self.met = defaultdict(Counter)
        self.hosts = Counter()
        self.neutral = Counter()

    def learn_day(self, games, scale):
        if self.season != games[0].contest.season:
            self.hosts.clear()
            self.neutral.clear()
        super().learn_day(games, scale)
        for g in games:
            h, a = any_sport.names(g.contest)
            for t, o, sign in [(h, a, 1), (a, h, -1)]:
                self.played[t] += 1
                self.met[t][o] += 1
                if g.contest.neutral:
                    self.neutral[t] += 1
                else:
                    self.hosts[t] += sign

    def odds(self, game, scale, seen):
        old = super().odds(game, scale, seen)

        def value(t):
            total = fsum(
                n * self.balance[o] / (self.played[o] + 3) for o, n in self.met.get(t, {}).items()
            )
            z = total / (self.played[t] + 3)
            if self.season == game.season:
                games = len(self.opponents.get(t, ()))
                z += 0.2 * self.hosts[t] / (games + 3) + 0.6 * self.neutral[t] / (games + 1)
            return z

        h, a = any_sport.names(game)
        return old._replace(schedule=old.schedule + _clip(value(h) - value(a), 0.4))


def evaluate(job):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    cutoff = min(YEARS) if development else CUTOFF
    rows, years, labels = [], [], []
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (VERSIONS["v11"][1](sport="college-football") for _ in range(2))
            new._football = Trial()
        days = defaultdict(list)
        for g in games:
            days[g["date"]].append(g)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for g in day.games:
                    q, a, b = old.components(g.contest)
                    quick, adaptive, p = new.components(g.contest)
                    if (q, a, b.draw) != (quick, adaptive, p.draw):
                        raise ValueError("Changed control or draw forecast")
                    rows.append((q, a, b, p))
                    years.append(year)
                    labels.append(_outcome(g.margin))
            old.learn_day(day.games)
            new.learn_day(day.games)
    p = np.asarray(rows)
    if not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid probabilities")
    return scores(p, np.array(labels)), np.array(years)


def report(results, restart, values, years):
    for year in [None, *np.unique(years)]:
        sample = values if year is None else values[years == year]
        ok = results.add(year or "all", restart, sample[:, 2:])
        if year is None:
            passed = ok
            print("Quick, Adaptive", *sample[:, :2].mean(0).flat)
    pair = values[:, 2:]
    wins, interval = season_check(pair, years)
    print("Improved", *wins, "intervals", *interval.flat)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true", help="Reproduce the evaluation results")
    results = Comparison()
    args = parser.parse_args()
    jobs = [(r, args.development) for r in (True, False)]
    with ProcessPoolExecutor(2) as pool:
        passes = [
            report(results, r, *result)
            for (r, _), result in zip(jobs, pool.map(evaluate, jobs), strict=True)
        ]
    print("Both comparisons passed", all(passes))
    if args.check:
        results.check(__file__)
        if all(passes):
            parser.exit(1, "Unexpected college decision\n")


if __name__ == "__main__":
    main()
