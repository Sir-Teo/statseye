"""Time between earlier opponents' matches. See opponent_gaps.md."""

import argparse
import csv
from collections import defaultdict
from math import fsum, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names
from statseye.league_blend import _chance

from .opponents import check_control, report, samples
from .paired import Comparison, VerifyTrial, changed_picks
from .report import scores
from .sports import VERSIONS

Baseline, Current = VERSIONS["v20"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.gaps = defaultdict(list)
        self.last = {}

    def learn_day(self, games):
        pending = []
        for g in games:
            a, b = names(g.contest)
            at = g.contest.at
            for player, opponent in ((a, b), (b, a)):
                days = (at - self.last[opponent]) / DAY if opponent in self.last else 60
                pending.append((player, at, min(1, days / 60)))
        super().learn_day(games)
        for player, at, gap in pending:
            self.last[player] = at
            self.gaps[player].append((at, gap))

    def gap(self, name, at):
        past = [gap for when, gap in self.gaps.get(name, ()) if 0 < at - when <= 365 * DAY]
        return fsum(past) / (len(past) + 2)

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
        z = log(p.home / p.away)
        shift = 0.15 * (self.gap(away, game.at) - self.gap(home, game.at)) * min(1, abs(z) / 0.30)
        if not shift:
            return q, a, p
        win = _chance(z + shift)
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def summarize(results, label, restart, days, p, y):
    z = np.log(p[:, :, 0] / p[:, :, 2])
    shift = abs(z[:, 1] - z[:, 0])
    if (shift > np.minimum(0.15, 0.5 * abs(z[:, 0])) + 1e-12).any() or changed_picks(p).any():
        raise ValueError("Tennis correction exceeded limit or changed picks")
    values = scores(p, y)
    passed = results.add(label, restart, values)
    results.rows[-1].append(str((shift > 1e-12).sum()))
    if label.startswith("both"):
        report(days, values)
        if label == "both":
            check_control(restart, values, "v19")
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].append("affected")
    passed = []
    for first, last, lag, suffix, group, pooled in samples(
        (Baseline, Verified if args.check else Current),
        development=args.development,
        workers=args.workers,
    ):
        for tour, data in [*group, ("both", pooled)]:
            ok = summarize(results, tour + suffix, first == last, *data)
            if tour == "both" and lag == 1:
                passed.append(ok)
    if not args.development:
        with Path(__file__).with_name("field.csv").open(newline="") as f:
            expected = [r[:6] for r in csv.reader(f) if not r[0].endswith("changed")]
        if expected != [r[:6] for r in results.rows]:
            raise ValueError("Unexpected tour scores")
    print("Required comparisons", passed)
    if args.check:
        results.check(__file__)
        if passed != [True, True]:
            parser.exit(1, "Tennis scores no longer pass both histories\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
