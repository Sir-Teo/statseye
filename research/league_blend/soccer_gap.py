"""Draw probabilities after the soccer history adjustment. See soccer_gap.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances

from . import draw_edge, draws
from .paired import changed_picks, loss_slopes
from .sports import VERSIONS

Baseline = VERSIONS["v33"][1]


def adjust(p):
    home = p.home / (p.home + p.away)
    gap = abs(2 * home - 1)
    weight = 0.10 * min(1, max(0, (gap - 0.10) / 0.20))
    target = 1.20 * home * (1 - home)
    draw = p.draw + min(0.015, max(-0.015, weight * (target - p.draw)))
    if draw == p.draw:
        return p
    return Chances((1 - draw) * home, draw, (1 - draw) * (1 - home))


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "soccer" and self._mix.draw_mode != "never"

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self.enabled
            and self.draws
            and not game.neutral
            and p.draw < 1 / 3
            and min(self._match(game).seen)
        ):
            return q, a, adjust(p)
        return q, a, p


def compare(job):
    group, restart, key, p, y, prior = draw_edge.forecasts(job, (Baseline, Trial))
    picks = changed_picks(p)
    if picks.any() or (abs(p[:, 1, 1] - p[:, 0, 1]) > 0.015 + 1e-12).any():
        raise ValueError("Soccer draw trial changed a favorite or exceeded the cap")
    metrics = draw_edge.draw_scores(p, y)
    slopes = loss_slopes(p, y)
    conditional = p[:, 0, 0] / (p[:, 0, 0] + p[:, 0, 2])
    strong = np.maximum(conditional, 1 - conditional) >= 0.90
    changed = abs(p[:, 1, 1] - p[:, 0, 1]) > 1e-12
    groups = []
    for mask in (changed & strong, changed & ~strong):
        delta = metrics[mask, 1] - metrics[mask, 0]
        groups.append(
            [
                mask.sum(),
                (y[mask] == 1).sum(),
                *p[mask, :, 1].sum(0),
                *delta.sum(0),
                *slopes[mask].sum(0),
            ]
        )
    return (group, restart, key, metrics, prior, picks), np.asarray(groups)


def summarize(records, development):
    totals = defaultdict(lambda: np.zeros((2, 10)))
    comparisons = []
    for record, breakdown in records:
        totals[record[:2]] += breakdown
        comparisons.append(record)
    for (group, restart), breakdown in totals.items():
        for label, data in zip(("90%+", "below 90%"), breakdown, strict=True):
            print(
                group,
                "restart" if restart else "continuous",
                label,
                "affected, draws, expected, changes, slopes",
                *data,
            )
    source = "soccer_history.csv"
    rows, issues = draw_edge.summarize(comparisons, development, control=source)
    if not development:
        with Path(__file__).with_name(source).open(newline="") as f:
            expected = {
                (r[2], r[1]): [r[3], *r[7:10], r[-1]] for r in csv.reader(f) if r[0] == "earlier"
            }
        actual = {(r[1], r[2]): r[3:8] for r in rows if r[0] == "earlier"}
        if actual != expected:
            raise ValueError("Soccer history ranges changed")
    return rows, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--development", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        rows, issues = summarize(pool.map(compare, draws.jobs(args.development)), args.development)
    print("Failed comparisons", issues)
    if args.check:
        if issues != [
            ("primary", "restart", "log_loss"),
            ("primary", "restart", "draw_brier"),
            ("primary", "continuous", "half_brier"),
            ("primary", "continuous", "log_loss"),
            ("transfer", "continuous", "log_loss"),
        ]:
            parser.exit(1, "Unexpected soccer draw decision\n")
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Soccer draw comparison changed\n")
    else:
        for result in rows:
            print(",".join(result))


if __name__ == "__main__":
    main()
