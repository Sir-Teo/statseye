"""Retrospective check of the preceding season's goal difference."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from .draws import EXPECTED, jobs, report
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v7"][1]


class Trial(Baseline):
    def __init__(self, *, sport, promotion):
        super().__init__(sport=sport, promotion=promotion)
        self.season = None
        self.games = Counter()
        self.goals = Counter()
        self.last = {}

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            if self.season != c.season:
                self.season = c.season
                self.last = {t: self.goals[t] / (6 + n) for t, n in self.games.items()}
                self.goals.clear()
                self.games.clear()
            h, a = names(c)
            self.goals[h] += g.margin
            self.goals[a] -= g.margin
            self.games.update((h, a))

    def forecast(self, game):
        p = super().forecast(game)
        h, a = names(game)
        if not min(self.counts[h], self.counts[a]):
            return p
        if game.season != self.season:
            x = self.goals[h] / (6 + self.games[h]) - self.goals[a] / (6 + self.games[a])
        else:
            x = (
                (self.last.get(h, 0) - self.last.get(a, 0))
                * 16
                / (16 + self.games[h] + self.games[a])
            )
        if not x:
            return p
        z = min(0.25, max(-0.25, 0.2 * x / self._adaptive._scale))
        win = p.home / (p.home + p.away * exp(-z))
        return Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def evaluate(job):
    group, league, seasons, cutoff, restart = job
    p, y, _ = paired_models("soccer", seasons, cutoff, restart, Baseline, Trial)
    if restart and not np.array_equal(p[:, 0], p[:, 1]):
        raise ValueError("Restarts changed")
    return group, league, restart, np.dstack((scores(p, y), (p[:, :, 1] - (y == 1)[:, None]) ** 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    samples = defaultdict(dict)
    with ProcessPoolExecutor(args.workers) as pool:
        for group, league, restart, values in pool.map(evaluate, jobs(args.development)):
            samples[group, restart][league] = values
    if not args.development:
        coverage = {k: (len(v), sum(map(len, v.values()))) for k, v in samples.items()}
        if coverage != EXPECTED:
            raise ValueError(f"Unexpected sample sizes {coverage}")
        passed = True
        for group in ("primary", "transfer"):
            old, new = np.concatenate(list(samples[group, False].values())).mean(0)
            passed &= bool(np.all(new[:2] < old[:2]))
        print("Both continuous losses fell in each sample", passed)
    for k, v in samples.items():
        print(k)
        report(v)


if __name__ == "__main__":
    main()
