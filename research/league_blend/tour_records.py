"""Tennis confidence with one to four previous matches. See tour_records.md."""

import argparse
import csv
from math import log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.league_blend import _chance

from .opponents import check_control, report, samples
from .paired import Comparison, VerifyTrial, changed_picks
from .report import scores
from .sports import VERSIONS

Baseline, Current = VERSIONS["v21"]


class Trial(Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral or p.draw >= 1 / 3:
            return q, a, p
        h, v = self._match(game).seen
        if not 1 <= min(h, v) < 5:
            return q, a, p
        z = log(p.home / p.away)
        target = (h - v) / (h + v + 1)
        weight = 0.15 * min(1, max(h, v) / 10) * min(1, abs(z) / 0.30)
        shift = weight * max(-1, min(1, target - z))
        if not shift:
            return q, a, p
        win = _chance(z + shift)
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def summarize(results, label, restart, days, p, y, *, version="v20"):
    z = np.log(p[:, :, 0] / p[:, :, 2])
    shift = abs(z[:, 1] - z[:, 0])
    if (shift > np.minimum(0.15, 0.5 * abs(z[:, 0])) + 1e-12).any() or changed_picks(p).any():
        raise ValueError("Tennis correction exceeded limit or changed picks")
    values = scores(p, y)
    passed = results.add(label, restart, values)
    changed = shift > 1e-12
    results.rows[-1].append(str(changed.sum()))
    if label.startswith("both"):
        report(days, values)
        if label == "both":
            check_control(restart, values, version)
        confidence = p.max(2)
        for mask in (changed, changed & (confidence[:, 0] >= 0.8)):
            if mask.any():
                print("Affected", mask.sum(), confidence[mask].mean(0), values[mask, 0, 2].mean())
    return passed


def check_previous(results, path):
    with path.open(newline="") as f:
        rows = csv.reader(f)
        next(rows)
        expected = [r[:3] + r[6:9] for r in rows]
    if expected != [r[:6] for r in results.rows[1:]]:
        raise ValueError("Unexpected tour scores")


def run_study(source, description, verified, *, version, control, previous):
    """Check both histories against the preceding tennis and all-sport snapshots."""
    baseline, current = VERSIONS[version]
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].append("affected")
    passed = []
    for first, last, lag, suffix, group, pooled in samples(
        (baseline, verified if args.check else current),
        development=args.development,
        workers=args.workers,
    ):
        for tour, data in [*group, ("both", pooled)]:
            ok = summarize(results, tour + suffix, first == last, *data, version=control)
            if tour == "both" and lag == 1:
                passed.append(ok)
    if not args.development:
        check_previous(results, Path(source).with_name(previous))
    print("Required comparisons", passed)
    if args.check:
        results.check(source)
        if passed != [True, True]:
            parser.exit(1, "Tennis scores no longer pass both histories\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run_study(
        __file__, __doc__, Verified, version="v21", control="v20", previous="opponent_gaps.csv"
    )


if __name__ == "__main__":
    main()
