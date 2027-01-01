"""Tennis confidence after expected and unexpected wins. See tour_wins.md."""

import argparse
from collections import defaultdict
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from .opponents import samples
from .paired import Comparison
from .report import scores
from .sports import VERSIONS
from .tour_records import check_previous, summarize

Baseline = VERSIONS["v33"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.results = defaultdict(list)

    def learn_day(self, games):
        ready = self.prior >= 2 and self.prior > self.draws
        batch = []
        for g in games:
            gap = 0.0
            if ready:
                p = super().components(g.contest)[2]
                gap = p.home - p.away
            for name, sign in zip(names(g.contest), (1, -1), strict=True):
                value = sign * gap if sign * g.margin > 0 else 0.0
                batch.append((name, g.contest.at, value))
        super().learn_day(games)
        for name, at, value in batch:
            self.results[name].append((at, value))

    def record(self, name, at):
        gaps = [v for t, v in self.results.get(name, ()) if 0 < at - t <= 14 * DAY]
        return sum(gaps) / (len(gaps) + 2)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or not min(self._match(game).seen)
        ):
            return q, a, p
        h, v = (self.record(n, game.at) for n in names(game))
        z = log(p.home / p.away)
        shift = max(-0.15, min(0.15, 0.40 * (h - v))) * min(1, abs(z) / 0.30)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def by_direction(pair, y):
    """Separate increased confidence from reduced confidence on the same picks."""
    strength = abs(np.log(pair[:, :, 0] / pair[:, :, 2]))
    diff = strength[:, 1] - strength[:, 0]
    values = scores(pair, y)
    for label, mask in (("sharper", diff > 1e-12), ("softer", diff < -1e-12)):
        if mask.any():
            old, new = values[mask].mean(0)
            print(label, mask.sum(), pair[mask].max(2).mean(0), old[2], (new - old)[:2])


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
        (Baseline, Trial), development=args.development, workers=args.workers
    ):
        for tour, data in [*group, ("both", pooled)]:
            passed = summarize(results, tour + suffix, first == last, *data, version="v33")
            if tour == "both" and lag == 1:
                decisions.append(passed)
        by_direction(*pooled[1:])
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_losses.csv"))
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, False]:
            parser.exit(1, "Unexpected tennis result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
