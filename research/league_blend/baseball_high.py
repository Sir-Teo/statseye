"""Check recent high-scoring baseball games. See baseball_high.md."""

import argparse
from collections import defaultdict, deque
from math import fsum
from pathlib import Path

from statseye.any_sport import DAY, names

from .baseball_runs import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.seasons = defaultdict(lambda: (0, 0.0))
        self.recent = defaultdict(deque)

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        today = defaultdict(list)
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            c = g.contest
            today[c.season].append(g.total)
            for team in names(c):
                window = self.recent[c.season, team]
                while window and c.at - window[0][0] > 28 * DAY:
                    window.popleft()
                window.append((c.at, g.total))
        for season, totals in today.items():
            n, runs = self.seasons[season]
            self.seasons[season] = n + len(totals), runs + fsum(totals)

    def raw_shift(self, game):
        n, runs = self.seasons.get(game.season, (0, 0))
        if not runs or game.neutral:
            return 0.0
        threshold = 1.25 * (runs / n)
        fractions = []
        for team in names(game):
            past = [
                r
                for at, r in self.recent.get((game.season, team), ())
                if 0 < game.at - at <= 28 * DAY
            ]
            if len(past) < 15:
                return 0.0
            fractions.append(sum(r >= threshold for r in past) / len(past))
        home, away = fractions
        return 0.10 * (away - home)

    def components(self, game):
        quick, adaptive, p = super().components(game)
        shift = self.raw_shift(game)
        if self.shifts is not None:
            self.shifts.append(shift)
        return quick, adaptive, adjusted(p, shift)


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
            source.with_name("baseball_high_development.csv") if args.development else source
        )
        expected = [True] * 6 if args.development else [True, False, True, True, False, False]
        if passed != args.development or checks != expected:
            parser.exit(1, f"Unexpected baseball decision {checks}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
