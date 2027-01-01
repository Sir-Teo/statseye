"""Test the home and away frequency of one-run baseball games. See baseball_one_run.md."""

import argparse
from collections import Counter
from pathlib import Path

from statseye.any_sport import names

from .baseball_runs import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.games = Counter()
        self.close = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        for g in games:
            c = g.contest
            if c.neutral:
                continue
            for venue, team in enumerate(names(c)):
                key = c.season, team, venue
                self.games[key] += 1
                self.close[key] += abs(g.margin) == 1

    def balance(self, season, team):
        keys = [(season, team, venue) for venue in range(2)]
        if not any(self.games[k] for k in keys):
            return None
        home, away = ((self.close[k] - 0.30 * self.games[k]) / (20 + self.games[k]) for k in keys)
        return home - away

    def raw_shift(self, game):
        if self._baseball is None or game.neutral:
            return 0.0
        home, away = (self.balance(game.season, t) for t in names(game))
        if home is None or away is None:
            return 0.0
        return 0.20 * (home - away)

    def components(self, game):
        q, a, p = super().components(game)
        shift = self.raw_shift(game)
        if self.shifts is not None:
            self.shifts.append(shift)
        return q, a, adjusted(p, max(-0.10, min(0.10, shift)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, checks, passed = run(args.workers, args.development, models=(Baseline, Trial))
    if args.check:
        source = Path(__file__)
        results.check(
            source.with_name("baseball_one_run_development.csv") if args.development else source
        )
        if passed != args.development or checks != [args.development] * 6:
            parser.exit(1, f"Unexpected baseball decision {checks}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
