"""Check tennis confidence using both players' recent activity. See tour_activity.md."""

import argparse
from math import copysign, log
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names

from .opponents import samples
from .paired import Comparison, VerifyTrial
from .report import scores
from .sports import VERSIONS
from .strength import adjusted
from .tour_losses import competition_labels
from .tour_records import check_previous, summarize

Baseline, Current = VERSIONS["v39"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.last_played = {}

    def learn_day(self, games):
        super().learn_day(games)
        for result in games:
            for team in names(result.contest):
                self.last_played[team] = result.contest.at

    def components(self, game):
        q, a, p = super().components(game)
        players = names(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or any(name not in self.last_played for name in players)
        ):
            return q, a, p
        active = sum(0 < game.at - self.last_played[name] <= 4 * DAY for name in players)
        z = log(p.home / p.away)
        scale = (-0.15, 0.0, 0.10)[active]
        shift = scale * copysign(min(1.0, abs(z) / 0.30), z)
        return q, a, adjusted(p, shift)


class Verified(VerifyTrial, Current):
    trial = Trial


def report_groups(pair, y):
    confidence = pair.max(axis=2)
    change = confidence[:, 1] - confidence[:, 0]
    values = scores(pair, y)
    for key, mask in (("both active", change > 1e-12), ("neither active", change < -1e-12)):
        if mask.any():
            old, new = values[mask].mean(0)
            print(key, mask.sum(), *confidence[mask].mean(0), old[2], *(new - old)[:2])


def report_completed(group, first, last, lag):
    """Exclude retirements only from scoring, after making every forecast."""
    completed = []
    for key, (days, pair, y) in group:
        when, outcome, _, _, retired, _ = competition_labels(key, first, last, lag).T
        if not np.array_equal(when, days) or not np.array_equal(outcome, y):
            raise ValueError("Retirement labels differ from scored tennis matches")
        completed.append(scores(pair, y)[retired == 0])
    values = np.concatenate(completed)
    old, new = values.mean(0)
    print("Completed", first, last, lag, len(values), *old[:2], *new[:2])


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
            passed = summarize(results, tour + suffix, first == last, *data, version="v38")
            if tour == "both" and lag == 1:
                decisions.append(passed)
        report_groups(*pooled[1:])
        if not args.development:
            report_completed(group, first, last, lag)
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_breaks.csv"))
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
