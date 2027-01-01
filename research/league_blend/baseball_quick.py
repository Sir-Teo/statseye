"""Shift weight from Quick to the baseball schedule estimate. See baseball_quick.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances

from .baseball_weights import log_bound
from .paired import Comparison, adjustment_slopes, changed_picks
from .records import season_check
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels

Baseline = VERSIONS["v39"][1]


def raw_shift(quick, target):
    if target is None or not quick.home + quick.away:
        return 0.0
    win = min(0.995, max(0.005, quick.home / (quick.home + quick.away)))
    return (target - log(win / (1 - win))) / 8


def adjust(p, quick, target):
    if target is None or p.home == p.away:
        return p
    delta = raw_shift(quick, target)
    cap = min(0.10, abs(log(p.home / p.away)) / 2)
    shift = min(cap, max(-cap, delta))
    if not shift:
        return p
    home = p.home / (p.home + p.away * exp(-shift))
    new = Chances((1 - p.draw) * home, p.draw, (1 - p.draw) * (1 - home))
    if any((a == max(p)) != (b == max(new)) for a, b in zip(p, new, strict=True)):
        return p
    return new


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts

    def components(self, game):
        q, a, p = super().components(game)
        target = self._match(game).baseball_schedule
        if self.shifts is not None:
            self.shifts.append(raw_shift(q, target))
        return q, a, adjust(p, q, target)


def path_to_trial(pair, y, shifts):
    """Check that scaling the raw shift cannot cross a draw favorite or the log floor."""
    if (pair[:, :, 1] >= 1 / 3).any() or (pair[:, :, (0, 2)] <= 1e-9).any():
        raise ValueError("Cannot bound the clipped path")
    z = np.log(pair[:, :, 0] / pair[:, :, 2])
    cap = np.minimum(0.10, abs(z[:, 0]) / 2)
    if not np.allclose(z[:, 1] - z[:, 0], np.clip(shifts, -cap, cap), atol=1e-12, rtol=0):
        raise ValueError("Shift does not reproduce the trial")
    win = pair[:, 0, 0] / (pair[:, 0, 0] + pair[:, 0, 2])
    gradient = np.where(y == 1, 0.0, win - (y == 0))
    return np.column_stack((np.zeros_like(cap), shifts, cap, gradient))


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("mlb", cutoff if restart else first, last)
    shifts = []
    pair, y, years = paired_models(
        "baseball",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, shifts=shifts),
        check_inputs=True,
    )
    if changed_picks(pair).any():
        raise ValueError("Changed a baseball favorite")
    path = path_to_trial(pair, y, shifts)
    return (
        scores(pair, y),
        years,
        form_labels(seasons, cutoff, restart),
        np.column_stack((adjustment_slopes(pair, y), path)),
    )


def check_control(rows):
    with Path(__file__).with_name("baseball_weights.csv").open(newline="") as f:
        if [r[:6] for r in rows] != [r[:6] for r in csv.reader(f)]:
            raise ValueError("Baseball coverage or control scores changed")


def run(workers, development):
    results = Comparison()
    results.rows[0].extend(
        [
            "lower_brier_seasons",
            "lower_log_seasons",
            "brier_low95",
            "brier_high95",
            "log_low95",
            "log_high95",
            "probability_brier_slope",
            "probability_log_slope",
            "logit_log_slope",
            "raw_log_lower_bound",
        ]
    )

    def summarize(label, restart, values, years, slopes):
        improved = results.add(label, restart, values)
        wins, bounds = season_check(values, years)
        results.rows[-1].extend(
            [*(str(x) for x in wins), *(f"{x:.9f}" for x in bounds[:, :2].T.flat)]
        )
        results.rows[-1].extend(f"{x:.12f}" for x in slopes[:, :3].mean(0))
        results.rows[-1].append(f"{log_bound(slopes[:, 3:]):.12f}")
        for year in np.unique(years):
            old, new = values[years == year].sum(0)
            print(label, "restart" if restart else "continuous", year, *(new - old)[:2])
        return improved

    pooled = defaultdict(list)
    checks = []
    jobs = [(key, restart, development) for key in SPLIT for restart in (True, False)]
    with ProcessPoolExecutor(workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            values, years, swings, slopes = data
            checks.append(summarize(key + "-all", restart, values, years, slopes))
            subset = values[swings], years[swings], slopes[swings]
            outside = values[~swings]
            print(
                "Outside swings",
                key,
                restart,
                len(outside),
                *(outside[:, 1] - outside[:, 0]).sum(0),
            )
            summarize(key + "-swing", restart, *subset)
            pooled[restart].append(subset)
    for restart, samples in pooled.items():
        merged = (np.concatenate(v) for v in zip(*samples, strict=True))
        checks.append(summarize("pooled-swing", restart, *merged))
    if not development:
        check_control(results.rows)
    print("Probability checks", checks)
    return results, checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, checks = run(args.workers, args.development)
    if args.check:
        results.check(__file__)
        if checks != [False] * 6:
            parser.exit(1, "Unexpected baseball decision\n")
    else:
        for row in results.rows:
            print(",".join(row))
