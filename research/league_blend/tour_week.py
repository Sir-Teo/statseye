"""Tennis opponents active in the preceding week. See tour_week.md."""

import argparse
from collections import defaultdict
from datetime import date
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from .opponents import samples
from .paired import Comparison, adjustment_slopes
from .report import scores
from .sports import VERSIONS
from .tour_records import check_previous, summarize

Baseline = VERSIONS["v30"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.dates = {}
        self.meetings = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            at = g.contest.at
            a, b = names(g.contest)
            for player, other in ((a, b), (b, a)):
                last = self.dates.get(other)
                active = last is not None and 0 < at - last <= 7 * DAY
                self.meetings[player].append((at, active))
        for g in games:
            for name in names(g.contest):
                self.dates[name] = g.contest.at

    def fraction(self, name, at):
        flags = [v for t, v in self.meetings.get(name, ()) if 0 < at - t <= 60 * DAY]
        return sum(flags) / (len(flags) + 2)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or not min(self._match(game).seen)
        ):
            return q, a, p
        home, away = names(game)
        difference = self.fraction(home, game.at) - self.fraction(away, game.at)
        shift = 0.15 * difference * min(1, abs(log(p.home / p.away)) / 0.30)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def shared_window(data, year):
    """Both the 60-day window and the preceding week now start in this season."""
    days, pair, y = data
    mask = days >= date(year, 1, 1).toordinal() + 67
    return days[mask], pair[mask], y[mask]


def compare_histories(restart, continuous):
    days, p, y = restart
    later, q, actual = continuous
    if not np.array_equal(days, later) or not np.array_equal(y, actual):
        raise ValueError("Mismatched tennis dates or outcomes")
    shifts = np.array([pair[:, 1, 0] - pair[:, 0, 0] for pair in (p, q)])
    common = (abs(shifts) > 1e-12).all(0)
    if (shifts[0, common] * shifts[1, common] <= 0).any():
        raise ValueError("The same opponent activity favored different players")
    print("Shared dates", len(days), "changed in both histories", common.sum())
    favored = np.where(shifts[0, common] > 0, 0, 2)
    print("Wins by player receiving the boost", (y[common] == favored).sum())
    for label, pair in (("restart", p), ("continuous", q)):
        selected = pair[common]
        probs = selected[np.arange(len(selected)), :, favored]
        means = scores(selected, y[common]).mean(0)
        print(
            label,
            "boosted player's mean win probabilities",
            probs.mean(0),
            "loss changes",
            *(means[1] - means[0])[:2],
        )
    return common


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
    windows = {}
    for first, last, lag, suffix, group, pooled in samples(
        (Baseline, Trial), development=args.development, workers=args.workers
    ):
        restart = first == last
        for tour, data in [*group, ("both", pooled)]:
            passed = summarize(results, tour + suffix, restart, *data, version="v30")
            if tour == "both" and lag == 1:
                decisions.append(passed)
        if not args.development:
            days, pair, y = pooled
            print("Mean loss slopes", adjustment_slopes(pair, y).mean(0))
            if restart:
                windows[lag] = shared_window(pooled, last)
            else:
                compare_histories(windows[lag], shared_window(pooled, last))
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_field.csv"))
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
