"""Check fixed baseball averages on continuous histories. See baseball_high.md and baseball_streak.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from . import baseball_high, baseball_quick, baseball_runs, baseball_streak, baseball_weights
from .paired import adjustment_slopes
from .rematches import SPLIT
from .report import scores
from .sports import inputs, paired_models
from .surprises import form_labels

TRIALS = (baseball_high, baseball_quick, baseball_runs, baseball_weights, baseball_streak)


def brier_bound(pair, outcomes):
    """Per-game lower bound for fixed averages of final decisive log odds.

    Use the same curvature floor for every candidate on a given fixture.
    See baseball_high.md for the argument for combining these bounds.
    """
    home, _, away = pair.transpose(2, 0, 1)
    log_odds = np.log(home / away)
    shift = log_odds[:, 1] - log_odds[:, 0]
    radius = 0.201
    if (abs(shift) > radius).any():
        raise ValueError("Baseball adjustment outside curvature interval")
    mass = home[:, 0] + away[:, 0]
    win = home[:, 0] / mass
    target = 1.0 - outcomes
    gradient = mass * win * (1 - win) * (mass * (2 * win - 1) - target)
    ends = 1 / (1 + np.exp(-log_odds[:, :1] + np.array([-radius, radius])))
    gap = 2 * ends - 1
    bracket = 2 * mass[:, None] * ends * (1 - ends) - gap * (mass[:, None] * gap - target[:, None])
    curvature = mass * 0.25 * np.minimum(0, bracket.min(1))
    return gradient * shift + 0.5 * curvature * shift**2


def replay(job):
    model, key = job
    return evaluate(TRIALS[model], key, False)


def evaluate(script, key, restart):
    trial = script.Trial
    if script is baseball_weights:
        trial = partial(trial, variants=[], paths=[])
    first, cutoff, last = SPLIT[key]
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    p, y, _ = paired_models(
        sport, seasons, cutoff, restart, baseball_high.Baseline, trial, check_inputs=True
    )
    swings = form_labels(seasons, cutoff, restart)
    effects = np.column_stack((adjustment_slopes(p, y), brier_bound(p, y)))
    with Path(script.__file__).with_suffix(".csv").open() as f:
        expected = {
            r[0]: r for r in csv.reader(f) if r[1] == ("restart" if restart else "continuous")
        }
    values = scores(p, y)
    for tag, mask in [("all", np.ones(len(y), bool)), ("swing", swings)]:
        if [str(mask.sum()), *(f"{v:.9f}" for v in values[mask].mean(0).flat)] != expected[
            key + "-" + tag
        ][2:9]:
            raise ValueError(script.__name__)
    return effects, swings


def summarize(results):
    rows = [
        [
            "trial",
            "sample",
            "games",
            "probability_brier",
            "probability_log",
            "log_odds_log",
            "log_odds_brier_bound",
        ]
    ]
    for i, script in enumerate(TRIALS):
        (recent, m), (transfer, n) = results[2 * i : 2 * i + 2]
        for name, part in [
            ("recent-all", recent),
            ("transfer-all", transfer),
            ("pooled-swing", np.concatenate([recent[m], transfer[n]])),
        ]:
            rows.append(
                [
                    Path(script.__file__).stem,
                    name,
                    str(len(part)),
                    *(f"{x:.12f}" for x in part.mean(0)),
                ]
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(i, key) for i in range(len(TRIALS)) for key in ("recent", "transfer")]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = summarize(list(pool.map(replay, jobs)))
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                raise ValueError("Changed continuous baseball loss slopes")
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
