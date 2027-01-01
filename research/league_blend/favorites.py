"""Basketball confidence from the margin rating. See favorites.md."""

import argparse
import csv
from math import exp, log
from pathlib import Path

from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import surprises
from .sports import VERSIONS

Baseline = VERSIONS["v19"][1]


class Trial(Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        match = self._match(game)
        if min(match.seen) < 5:
            return q, a, p
        z = log(p.home / p.away) - 0.25 * match.rest_edge - match.workload
        weight = 0.20 * match.prior / (100 + match.prior)
        shift = min(1, max(0, abs(z) - 0.40)) * _clip(weight * (match.margin_logit - z), 0.25)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def check_control(rows, snapshot="surprises.csv"):
    with Path(__file__).with_name(snapshot).open(newline="") as f:
        expected = [r[:3] + r[6:9] for r in list(csv.reader(f))[1:]]
    if [r[:6] for r in rows[1:]] != expected:
        raise ValueError("Basketball control mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--archive", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    models = Baseline, Trial
    if args.archive or args.check:
        results, decisions = surprises.by_history(
            args.workers, models, [("v19", 3)], keep_favorites=True
        )
        print("Archive comparisons", decisions)
        if args.check:
            results.check(Path(__file__).with_name("favorites-archive.csv"))
            if decisions != [True, True]:
                parser.exit(1, "Unexpected basketball archive result\n")
        else:
            for row in results.rows:
                print(",".join(row))
            return
    results, decisions = surprises.run_samples(args.workers, args.development, models, 0.25)
    if not args.development:
        check_control(results.rows)
    print("Required comparisons", decisions)
    if any(int(r[-2]) for r in results.rows[1:]):
        raise ValueError("Changed favorites")
    if args.check:
        results.check(__file__)
        if decisions != [False, False, True, True]:
            parser.exit(1, "Unexpected basketball evaluation result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
