"""Check tennis forecasts against the experience of previously faced opponents."""

import argparse
from collections import defaultdict
from math import log

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names
from statseye.league_blend import _chance

from .opponents import check_control, report, samples
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS

Control = VERSIONS["v15"][1]


class OpponentHistory:
    def __init__(self, *, sport="tennis", draws="auto"):
        if sport != "tennis":
            raise ValueError("Tennis only")
        super().__init__(sport=sport, draws=draws)
        self.field = defaultdict(list)

    def learn_day(self, games):
        # All opponents on the date get the same pre-date experience flag.
        pending = []
        for g in games:
            a, b = names(g.contest)
            pending.append((a, g.contest.at, self.counts[b] == 0))
            pending.append((b, g.contest.at, self.counts[a] == 0))
        super().learn_day(games)
        for name, when, new in pending:
            self.field[name].append((when, new))

    def fraction(self, name, at):
        first = [new for when, new in self.field.get(name, ()) if 0 < at - when <= 365 * DAY]
        return sum(first) / (len(first) + 2)


class Trial(OpponentHistory, Control):
    def components(self, game):
        q, s, p = super().components(game)
        a, b = names(game)
        if not game.neutral or min(self.counts[a], self.counts[b]) == 0:
            return q, s, p
        delta = 0.15 * (self.fraction(b, game.at) - self.fraction(a, game.at))
        if not delta:
            return q, s, p
        win = _chance(log(p.home / p.away) + delta)
        return q, s, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def summarize(results, label, restart, days, p, y):
    odds = np.log(p[:, :, 0] / p[:, :, 2])
    if (abs(odds[:, 1] - odds[:, 0]) > 0.15 + 1e-12).any():
        raise ValueError("Tennis adjustment exceeded its bound")
    values = scores(p, y)
    passed = results.add(label, restart, values)
    changed = changed_picks(p)
    print("Changed picks", changed.sum(), "affected", (p[:, 0, 0] != p[:, 1, 0]).sum())
    if label.startswith("both"):
        # Diagnostic only. Do not select a model by the outcome of these subsets.
        for name, mask in [("unchanged", ~changed), ("changed", changed)]:
            if mask.any():
                results.add(f"{label} {name}", restart, values[mask])
        report(days, values)
        if label == "both":
            check_control(restart, values, "v15")
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    decisions = []
    for first, last, lag, suffix, group, pooled in samples(
        (Control, Trial), development=args.development, workers=args.workers
    ):
        for tour, values in group:
            summarize(results, tour + suffix, first == last, *values)
        ok = summarize(results, "both" + suffix, first == last, *pooled)
        if lag == 1:
            decisions.append(ok)
    print("Probability comparisons passed", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True]:
            parser.exit(1, "Unexpected tennis decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
