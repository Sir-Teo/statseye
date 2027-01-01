"""Test baseball opponents' home margins against other visitors. See baseball_hosts.md."""

import argparse
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path

from statseye.any_sport import names
from statseye.league_blend import _clip

from .baseball_runs import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v48"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.opponents = defaultdict(Counter)
        self.hosts = defaultdict(lambda: (0, 0.0))

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        for g in games:
            c = g.contest
            if c.neutral:
                continue
            home, away = names(c)
            self.opponents[c.season, home][away] += 1
            self.opponents[c.season, away][home] += 1
            for visitor in (None, away):
                key = c.season, home, visitor
                n, total = self.hosts[key]
                self.hosts[key] = n + 1, total + g.margin

    def raw_shift(self, game):
        scale = self._adaptive._scale
        if self._baseball is None or game.neutral or not scale:
            return 0.0
        home, away = names(game)
        if any((game.season, t) not in self.opponents for t in (home, away)):
            return 0.0

        def schedule(team):
            counts = self.opponents[game.season, team]
            terms = []
            for opponent, meetings in counts.items():
                n, total = self.hosts.get((game.season, opponent, None), (0, 0))
                k, direct = self.hosts.get((game.season, opponent, team), (0, 0))
                other = n - k
                value = ((total - direct) / scale - 0.08 * other) / (15 + other)
                terms.append(meetings * value)
            return fsum(terms) / (60 + counts.total())

        return schedule(home) - schedule(away)

    def components(self, game):
        quick, adaptive, p = super().components(game)
        shift = self.raw_shift(game)
        if self.shifts is not None:
            self.shifts.append(shift)
        return quick, adaptive, adjusted(p, _clip(shift, 0.10))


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
            source.with_name("baseball_hosts_development.csv") if args.development else source
        )
        expected = [True] * 6 if args.development else [True, False, False, False, False, False]
        if passed != args.development or checks != expected:
            parser.exit(1, f"Unexpected baseball decision {checks}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
