"""Separate the fixed basketball trial by current schedule. See basketball_day_off.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import basketball_day_off as study
from .form import SPLIT
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import inputs, paired_models


def replay(job):
    key, restart = job
    first, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else first, end)
    gaps = []

    class Logged(study.Trial):
        def components(self, game):
            gaps.append([self._adaptive.days_since(team, game) or 0 for team in names(game)])
            return super().components(game)

    p, y, _ = paired_models(
        sport, seasons, cutoff, restart, study.Baseline, Logged, check_inputs=True
    )
    return p, y, np.asarray(gaps)


def groups(gaps):
    short = (gaps == 1).any(1)
    long = ((gaps >= 3) & (gaps <= 9)).any(1)
    return {"yesterday": short & ~long, "longer": long & ~short, "both": short & long}


def weighted_slopes(rows):
    """Combine total loss derivatives for the post-trial check in basketball_day_off.md."""
    totals = {}
    for sample, history, games, *values in rows[1:]:
        key, group = sample.rsplit("-", 1)
        totals[key, history, group] = int(games) * np.asarray(values[-3:], dtype=float)
    return {
        (history, group): 2.25 * totals["nba_recent", history, group]
        + totals["transfer", history, group]
        for history in ("restart", "continuous")
        for group in ("yesterday", "longer", "both")
    }


def summarize(blocks):
    with Path(study.__file__).with_suffix(".csv").open(newline="") as stream:
        reference = {(r[0], r[1]): r for r in csv.reader(stream)}
    result = Comparison()
    result.rows[0].extend(["changed_picks", "brier_slope", "log_slope", "log_odds_slope"])
    for restart in (True, False):
        transfer = (blocks[k, restart] for k in ("nba", "wnba"))
        pooled = tuple(np.concatenate(x) for x in zip(*transfer, strict=True))
        for key, (p, y, gaps) in (
            ("nba_recent", blocks["nba_recent", restart]),
            ("transfer", pooled),
        ):
            values = scores(p, y)
            affected = abs(p[:, 0, 0] - p[:, 1, 0]) > 1e-12
            if not np.array_equal(p[~affected, 0], p[~affected, 1]):
                raise ValueError("Schedule groups omit a changed forecast")
            changed = changed_picks(p)
            slopes = adjustment_slopes(p, y)
            categories = groups(gaps)
            if not np.all(sum(categories.values())[affected] == 1):
                raise ValueError("Expected one schedule category per changed forecast")
            check = Comparison()
            check.add(key, restart, values)
            row = check.rows[-1]
            if [*row, str(changed.sum()), str(affected.sum())] != reference[key, row[1]]:
                raise ValueError("Day-off comparison changed")
            for name, mask in categories.items():
                take = affected & mask
                result.add(key + "-" + name, restart, values[take])
                result.rows[-1].extend(
                    [str(changed[take].sum()), *(f"{x:.12f}" for x in slopes[take].mean(0))]
                )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(key, r) for key in SPLIT for r in (True, False)]
    with ProcessPoolExecutor(args.workers) as pool:
        results = summarize(dict(zip(jobs, pool.map(replay, jobs), strict=True)))
    if args.check:
        results.check(__file__)
        for key, slopes in weighted_slopes(results.rows).items():
            print(*key, *slopes)
            if not np.all(slopes > 0):
                raise ValueError("Recheck the schedule group loss bounds")
    else:
        for row in results.rows:
            print(",".join(row))
