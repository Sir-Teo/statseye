"""Test recent baseball records in wide and narrow games. See baseball_streak.md."""

import argparse
from collections import defaultdict, deque
from math import fsum, log
from pathlib import Path

from statseye.any_sport import names
from statseye.league_blend import _clip

from .baseball_runs import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.seasons = defaultdict(lambda: (0, 0.0))
        self.last_five = defaultdict(lambda: deque(maxlen=5))

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        today = defaultdict(list)
        league = defaultdict(list)
        for g in games:
            c = g.contest
            win = (g.margin > 0) - (g.margin < 0)
            league[c.season].append(abs(g.margin))
            for team, sign in zip(names(c), (1, -1), strict=True):
                today[c.season, team].append((sign * win, abs(g.margin)))
        for season, margins in league.items():
            n, total = self.seasons[season]
            self.seasons[season] = n + len(margins), total + fsum(margins)
        for key, rows in today.items():
            count = len(rows)
            avg = tuple(fsum(v) / count for v in zip(*rows, strict=True))
            self.last_five[key].extend([avg] * count)

    def offset(self, game, p):
        n, total = self.seasons.get(game.season, (0, 0.0))
        if game.neutral or not total or p.home == p.away:
            return 0.0
        values = []
        for team in names(game):
            past = self.last_five.get((game.season, team), ())
            if len(past) < 5:
                return 0.0
            result, margins = zip(*past, strict=True)
            relative = fsum(margins) / total * n / 5
            values.append(fsum(result) / 5 * _clip(relative - 1, 1))
        return _clip(0.025 * (values[0] - values[1]), abs(log(p.home / p.away)) / 2)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, preserve_favorites(p, self.offset(game, p), self.shifts)


def preserve_favorites(p, shift, shifts):
    """Apply the proposed change unless it changes any joint favorite."""
    after = adjusted(p, shift)
    if any((x == max(p)) != (y == max(after)) for x, y in zip(p, after, strict=True)):
        after, shift = p, 0.0
    if shifts is not None:
        shifts.append(shift)
    return after


def run_study(source, description, models, evaluation):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, checks, passed = run(args.workers, args.development, models=models)
    if any(int(row[10]) for row in results.rows[1:]):
        parser.exit(1, "Changed baseball favorites\n")
    if args.check:
        path = Path(source)
        results.check(path.with_name(path.stem + "_development.csv") if args.development else path)
        expected = [True] * 6 if args.development else evaluation
        if checks != expected or passed != all(expected):
            parser.exit(1, f"Unexpected baseball decision {checks}\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run_study(__file__, __doc__, (Baseline, Trial), [False, False, True, True, True, True])


if __name__ == "__main__":
    main()
