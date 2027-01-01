"""Test tennis confidence after breaks against active opponents. See tour_breaks.md."""

import argparse
from collections import defaultdict
from math import log
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from .opponents import samples
from .paired import Comparison, VerifyTrial
from .sports import VERSIONS
from .strength import adjusted
from .tour_records import check_previous, summarize

Baseline, Current = VERSIONS["v38"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.appearances = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            a, b = names(c)
            self.appearances[a].append((c.at, b))
            self.appearances[b].append((c.at, a))

    def active(self, player, at):
        return any(0 < at - t <= 3 * DAY for t, _ in self.appearances.get(player, ()))

    def rate(self, player, at):
        flags = [
            self.active(opponent, t)
            for t, opponent in self.appearances.get(player, ())
            if 0 < at - t <= 365 * DAY and not self.active(player, t)
        ]
        return sum(flags) / (len(flags) + 2)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or not min(self._match(game).seen)
        ):
            return q, a, p
        home, away = (self.rate(t, game.at) for t in names(game))
        z = log(p.home / p.away)
        shift = _clip(0.30 * (home - away), 0.15) * min(1.0, abs(z) / 0.30)
        return q, a, adjusted(p, shift)


class Verified(VerifyTrial, Current):
    trial = Trial


def describe(pair, y):
    shift = pair[:, 1, 0] - pair[:, 0, 0]
    changed = abs(shift) > 1e-12
    side = np.where(shift[changed] > 0, 0, 2)
    forecast = pair[changed][np.arange(len(side)), :, side]
    print("Player receiving increase", len(side), (y[changed] == side).sum(), *forecast.sum(0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].append("affected")
    decisions = []
    for first, last, lag, suffix, group, pooled in samples(
        (Baseline, Verified if args.check else Trial),
        development=args.development,
        workers=args.workers,
    ):
        for tour, data in [*group, ("both", pooled)]:
            passed = summarize(results, tour + suffix, first == last, *data, version="v37")
            describe(*data[1:])
            if tour == "both" and lag == 1:
                decisions.append(passed)
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_losses.csv"))
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True]:
            parser.exit(1, "Unexpected tennis result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
