"""Compare the NHL schedule rule with v16. See density.md."""

import argparse
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from math import exp

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .hockey import BLOCKS, DEV
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .workload import summarize

Baseline = VERSIONS["v16"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.dates = defaultdict(deque)

    def learn_day(self, games):
        super().learn_day(games)
        for result in games:
            game = result.contest
            for name in any_sport.names(game):
                history = self.dates[name]
                while history and game.at - history[0][0] > 9 * any_sport.DAY:
                    history.popleft()
                history.append((game.at, game.season))

    def components(self, game):
        quick, adaptive, old = super().components(game)

        def count(team):
            return sum(
                season == game.season and 0 < game.at - t <= 9 * any_sport.DAY
                for t, season in self.dates.get(team, ())
            )

        h, a = map(count, any_sport.names(game))
        if not min(h, a) or h == a:
            return quick, adaptive, old
        delta = _clip(0.04 * (a - h), 0.12)
        win = old.home / (old.home + old.away * exp(-delta))
        return quick, adaptive, Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))


def evaluate(job):
    key, (start, cutoff, end), restart = job
    sport, seasons = inputs("nhl", cutoff if restart else start, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, Baseline, Trial)
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)
    if (abs(shift) > 0.12 + 1e-12).any():
        raise ValueError("Schedule change exceeds limit")
    return scores(p, y), years, changed_picks(p), p[:, 0, 0] != p[:, 1, 0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    periods = DEV if args.development else BLOCKS
    jobs = [(k, block, r) for k, block in periods.items() for r in (True, False)]
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    transfer = defaultdict(list)
    decisions = []
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, _, restart), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            passed = summarize(results, key, restart, *data)
            if args.development or key == "primary":
                decisions.append(passed)
            if key in ("seventies", "later"):
                transfer[restart].append(data)
    for restart, blocks in transfer.items():
        data = map(np.concatenate, zip(*blocks, strict=True))
        decisions.append(summarize(results, "transfer", restart, *data))
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True, False, False]:
            parser.exit(1, "Unexpected hockey result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
