"""Test a neutral tennis adjustment after a gap longer than 60 days. See returns.md."""

import argparse

import numpy as np

from statseye.any_sport import names

from .opponents import check_control, report, samples
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS

Control = VERSIONS["v13"][1]


class Trial(Control):
    def __init__(self, *, sport="tennis", draws="auto"):
        if sport != "tennis":
            raise ValueError("Tennis only")
        super().__init__(sport=sport, draws=draws)
        self._mix.profile = self._mix.profile._replace(rest=0.30)

    def rest_edge(self, game):
        h, a = (self._adaptive.days_since(t, game) for t in names(game))
        if not game.neutral or h is None or a is None:
            return 0
        return int(a > 60) - int(h > 60)


def summarize(results, name, restart, days, p, y):
    values = scores(p, y)
    passed = results.add(name, restart, values)
    shift = p[:, 1, 0] - p[:, 0, 0]
    affected = shift != 0
    returning = np.where(shift > 0, 2, 0)
    prob = p[np.arange(len(y)), :, returning]
    odds = np.log(p[:, :, 0] / p[:, :, 2])
    if not np.allclose(odds[:, 1] - odds[:, 0], 0.30 * np.sign(shift), atol=1e-12, rtol=0):
        raise ValueError("Unexpected change in decisive odds")
    results.add(f"{name} affected", restart, values[affected])
    print(
        "Changed picks",
        changed_picks(p).sum(),
        "wins",
        (y[affected] == returning[affected]).sum(),
        "predicted",
        prob[affected].mean(0),
    )
    if name.startswith("both"):
        report(days, values)
        if name == "both":
            check_control(restart, values)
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
        days, p, y = pooled
        if (
            args.check
            and changed_picks(p).sum()
            != {(2026, 1): 19, (2025, 1): 12, (2026, 3): 32, (2025, 3): 15}[first, lag]
        ):
            parser.exit(1, "Unexpected number of changed favorites\n")
        ok = summarize(results, "both" + suffix, first == last, days, p, y)
        if lag == 1:
            decisions.append(ok)
    print("Passed", all(decisions))
    if args.check:
        results.check(__file__)
        if decisions != [False, False]:
            parser.exit(1, "Unexpected tennis decision\n")


if __name__ == "__main__":
    main()
