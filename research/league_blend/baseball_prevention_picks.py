"""Match the baseball swing games across histories. See baseball_prevention.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import baseball_prevention as study
from .paired import Comparison, changed_picks
from .rematches import SPLIT
from .report import scores
from .sports import inputs, paired_models
from .surprises import form_labels


def replay(job):
    period, restart = job
    first, cutoff, last = SPLIT[period]
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    ids = []
    shifts = []

    class Logged(study.Trial):
        def components(self, c):
            ids.append((c.season, c.at, c.event, *names(c)))
            return super().components(c)

    p, y, years = paired_models(
        sport,
        seasons,
        cutoff,
        restart,
        study.Baseline,
        partial(Logged, shifts=shifts),
        check_inputs=True,
    )
    swing = form_labels(seasons, cutoff, restart)
    if len(set(ids)) != len(ids) or len(ids) != len(y):
        raise ValueError("Missing or duplicate baseball fixture")
    idx = np.flatnonzero(swing)
    return [ids[i] for i in idx], p[swing], y[swing], years[swing], np.asarray(shifts)[swing]


def summarize(pairs):
    result = Comparison()
    result.rows = [
        [
            "sample",
            "history",
            "switched",
            "games",
            "base_picks",
            "trial_picks",
            "net_picks",
            "half_brier_change",
            "log_loss_change",
        ]
    ]
    with Path(study.__file__).with_suffix(".csv").open(newline="") as f:
        reference = {(row[0], row[1]): row[:11] for row in csv.reader(f)}
    for period in SPLIT:
        left, right = (pairs[period, r] for r in (True, False))
        if left[0] != right[0] or any(
            not np.array_equal(a, b) for a, b in zip(left[2:], right[2:], strict=True)
        ):
            raise ValueError("Different swing games, results or shifts across histories")
        both = changed_picks(left[1]) & changed_picks(right[1])
        for restart, (_, p, y, years, _) in ((True, left), (False, right)):
            mode = "restart" if restart else "continuous"
            changed = changed_picks(p)
            values = scores(p, y)
            check = Comparison()
            check.add(period + "-swing", restart, values)
            if [*check.rows[-1], str(changed.sum())] != reference[period + "-swing", mode]:
                raise ValueError("Unexpected baseball swing results")
            delta = values[:, 1, 2] - values[:, 0, 2]
            for label, mask in (
                ("both", both),
                ("this_history_only", changed & ~both),
                ("unchanged", ~changed),
            ):
                old, new = values[mask].sum(0)
                result.rows.append(
                    [
                        period,
                        mode,
                        label,
                        str(mask.sum()),
                        f"{old[2]:g}",
                        f"{new[2]:g}",
                        f"{new[2] - old[2]:g}",
                        *(f"{v / len(y):.12f}" for v in (new - old)[:2]),
                    ]
                )
                print(
                    period,
                    mode,
                    label,
                    "season net picks",
                    *(f"{yr}={delta[mask & (years == yr)].sum():g}" for yr in np.unique(years)),
                )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(period, r) for period in SPLIT for r in (True, False)]
    with ProcessPoolExecutor(args.workers) as pool:
        results = summarize(dict(zip(jobs, pool.map(replay, jobs), strict=True)))
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))
