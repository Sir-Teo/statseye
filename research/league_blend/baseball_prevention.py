"""Test runs allowed at five-game intervals. See baseball_prevention.md."""

import argparse
from collections import Counter, defaultdict, deque
from math import fsum
from pathlib import Path

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from .baseball_runs import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v55"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.totals = Counter()
        self.games = Counter()
        self.history = defaultdict(lambda: deque(maxlen=15))

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        today = defaultdict(list)
        for g in games:
            c = g.contest
            valid = g.total is not None and abs(g.margin) <= g.total <= 1e140
            if valid:
                self.totals[c.season] += g.total
                self.games[c.season] += 1
            for team, sign in zip(names(c), (1, -1), strict=True):
                allowed = (g.total - sign * g.margin) / 2 if valid else None
                today[c.season, team].append((c.at, allowed))
        for key, entries in today.items():
            # Count all appearances but never choose a leg by row order.
            self.history[key].extend(entries if len(entries) == 1 else [None] * len(entries))

    def signal(self, game, team, average):
        past = self.history.get((game.season, team), ())
        values = []
        for k in (1, 2, 3):
            lag = 5 * k
            if len(past) < lag or past[-lag] is None:
                continue
            when, allowed = past[-lag]
            if allowed is not None and lag * DAY <= game.at - when <= 7 * k * DAY:
                values.append(max(-3.0, 1 - allowed / average))
        return fsum(values) / 3

    def raw_shift(self, game):
        if self._baseball is None or game.neutral or self.totals[game.season] < 1e-140:
            return 0.0
        teams = names(game)
        if not all((game.season, t) in self.history for t in teams):
            return 0.0
        average = self.totals[game.season] / (2 * self.games[game.season])
        h, a = (self.signal(game, team, average) for team in teams)
        return 0.04 * (h - a)

    def components(self, game):
        q, a, p = super().components(game)
        shift = self.raw_shift(game)
        if self.shifts is not None:
            self.shifts.append(shift)
        return q, a, adjusted(p, _clip(shift, 0.10))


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
            source.with_name(source.stem + "_development.csv") if args.development else source
        )
        if passed != args.development or checks != [True] * 6:
            parser.exit(1, f"Unexpected baseball decision {checks}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
