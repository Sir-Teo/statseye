"""Basketball form comparison on the same splits as the 60-game record study."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from math import exp, fsum, log

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .paired import Comparison
from .records import PRIMARY, TRANSFER, season_check
from .report import scores
from .sports import VERSIONS, inputs, paired_models

SPLIT = {"nba_recent": PRIMARY["nba_recent"], **{k: TRANSFER[k] for k in ("nba", "wnba")}}


Baseline = VERSIONS["v11"][1]


class Trial(Baseline):
    def components(self, game):
        quick, adaptive, old = super().components(game)
        m = self._match(game)
        if m.win_record is None:
            return quick, adaptive, old

        def rate(name):
            games = self._records.teams[name]
            return fsum(islice(reversed(games), 10)) / (min(len(games), 10) + 5)

        home, away = any_sport.names(game)
        d = rate(home) - rate(away)
        z = log(old.home / old.away)
        strength = z - 0.25 * m.rest_edge - 0.40 * int(not game.neutral)
        z += _clip(0.10 * (d - 0.20 * strength), 0.15)
        win = 1 / (1 + exp(-z))
        return quick, adaptive, Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))


def evaluate(job):
    key, restart, development = job
    first, cutoff, end = SPLIT[key]
    if development:
        cutoff, end = first, cutoff - 1
    sport, seasons = inputs(key, cutoff if restart else first, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, Baseline, Trial)
    return scores(p, y), years


def report(results, key, restart, values, years):
    passed = results.add(key, restart, values)
    wins, bounds = season_check(values, years)
    print("Improved", *wins, "of", len(np.unique(years)), "intervals", *bounds.flat)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true", help="Reproduce the evaluation results")
    args = parser.parse_args()
    jobs = [
        (k, r, args.development)
        for k, (start, cutoff, _) in SPLIT.items()
        if not args.development or start < cutoff
        for r in (True, False)
    ]
    results = Comparison()
    transfer = defaultdict(list)
    passed = True
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, restart, _), (values, years) in zip(jobs, pool.map(evaluate, jobs), strict=True):
            ok = report(results, key, restart, values, years)
            if args.development or key == "nba_recent":
                passed &= ok
            else:
                transfer[restart].append((values, [f"{key}-{y}" for y in years]))
    for restart, blocks in transfer.items():
        values, years = (np.concatenate(parts) for parts in zip(*blocks, strict=True))
        passed &= report(results, "transfer", restart, values, years)
    print("Both losses lower in required comparisons", passed)
    if args.check:
        results.check(__file__)
        if passed:
            parser.exit(1, "Unexpected basketball decision\n")


if __name__ == "__main__":
    main()
