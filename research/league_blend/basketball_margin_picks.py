"""Attribute basketball margin-size changes to switched and retained picks."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .basketball_margin_size import Baseline, Trial
from .form import SPLIT
from .paired import Comparison, adjustment_slopes
from .report import scores
from .sports import inputs, paired_models
from .standings_picks import summarize


def replay(job):
    key, restart = job
    start, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else start, end)
    p, y, _ = paired_models(sport, seasons, cutoff, restart, Baseline, Trial, check_inputs=True)
    return p, y


def audit(workers):
    jobs = [(key, restart) for key in SPLIT for restart in (True, False)]
    with ProcessPoolExecutor(workers) as pool:
        blocks = dict(zip(jobs, pool.map(replay, jobs), strict=True))
    for restart in (True, False):
        blocks["transfer", restart] = tuple(
            np.concatenate(v)
            for v in zip(blocks["nba", restart], blocks["wnba", restart], strict=True)
        )
    results = Comparison()
    results.rows[0].extend(
        [
            "changed_picks",
            "old_correct_changed",
            "new_correct_changed",
            "expected_correct_changed",
            "max_favorite_at_trial",
            "changed_brier_contribution",
            "changed_log_contribution",
            "same_brier_contribution",
            "same_log_contribution",
            "brier_slope",
            "log_slope",
            "log_odds_slope",
        ]
    )
    with Path(__file__).with_name("basketball_margin_size.csv").open() as f:
        saved = [row[:11] for row in csv.reader(f) if not row[0].endswith("-swing")]
    for (key, restart), (p, y) in blocks.items():
        values = scores(p, y)
        results.add(key, restart, values)
        row = results.rows[-1]
        row.extend(summarize(p, values))
        row.extend(f"{x:.12f}" for x in adjustment_slopes(p, y).mean(0))
    if [row[:11] for row in results.rows] != saved:
        raise ValueError("Pick audit differs from the original basketball comparison")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = audit(args.workers)
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))
