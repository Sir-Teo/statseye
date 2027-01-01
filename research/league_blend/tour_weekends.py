"""Check neutral tennis confidence using weekends after a break. See tour_weekends.md."""

import argparse
from collections import defaultdict
from datetime import UTC, datetime
from math import log
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names

from .opponents import samples
from .paired import Comparison, adjustment_slopes
from .report import scores
from .sports import VERSIONS
from .strength import adjusted
from .tour_activity import report_completed
from .tour_records import check_previous, summarize

Baseline = VERSIONS["v39"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.dates = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            for player in names(g.contest):
                self.dates[player].append(g.contest.at)

    def rate(self, player, at):
        dates = self.dates.get(player, ())
        eligible = [
            t
            for t in dates
            if 0 < at - t <= 180 * DAY and not any(0 < t - prior <= 3 * DAY for prior in dates)
        ]
        return sum(datetime.fromtimestamp(t, UTC).weekday() >= 5 for t in eligible) / (
            2 + len(eligible)
        )

    def components(self, game):
        q, a, p = super().components(game)
        players = names(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or any(t not in self.dates for t in players)
        ):
            return q, a, p
        home, away = (self.rate(t, game.at) for t in players)
        scale = min(1.0, abs(log(p.home / p.away)) / 0.30)
        shift = max(-0.15, min(0.15, 0.30 * (home - away))) * scale
        return q, a, adjusted(p, shift)


def report_increases(pair, y):
    changes = pair[:, 1, 0] - pair[:, 0, 0]
    take = np.flatnonzero(abs(changes) > 1e-15)
    side = np.where(changes[take] > 0, 0, 2)
    print("Raised", len(take), *pair[take, :, side].sum(0), (side == y[take]).sum())


def compare_histories(restarted, continuous):
    """Match the scored suffix on each tour before separating early and late results."""
    groups = defaultdict(list)
    for (tour, fresh), (other, carried) in zip(restarted, continuous, strict=True):
        days, pair, y = fresh
        dates, full, outcomes = carried
        if (
            tour != other
            or len(dates) < len(days)
            or not np.array_equal(dates[-len(days) :], days)
            or not np.array_equal(outcomes[-len(days) :], y)
        ):
            raise ValueError("Mismatched tennis samples")
        retained = full[-len(days) :]
        # Allow 180 days for the rate and three more for its break classification.
        late = days - dates.min() >= 183
        for label, mask in [("early", ~late), ("late", late)]:
            if not mask.any():
                continue
            losses = []
            for p in (pair, retained):
                values = scores(p[mask], y[mask])
                losses.extend((values[:, 1, :2] - values[:, 0, :2]).sum(0))
            groups[label].append([mask.sum(), *losses])
    for label, blocks in groups.items():
        print("Common matches", label, *np.sum(blocks, axis=0))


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
        (Baseline, Trial),
        development=args.development,
        workers=args.workers,
    ):
        for tour, data in [*group, ("both", pooled)]:
            passed = summarize(results, tour + suffix, first == last, *data, version="v39")
            if tour == "both" and lag == 1:
                decisions.append(passed)
        report_increases(*pooled[1:])
        if not args.development:
            report_completed(group, first, last, lag)
            print("Slopes", first, last, lag, *adjustment_slopes(*pooled[1:]).mean(0))
            if first == last:
                restarted = group
            else:
                compare_histories(restarted, group)
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_activity.csv"))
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
