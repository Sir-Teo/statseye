"""Check fixed basketball probability averages. See basketball_variance.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from . import basketball_openers, basketball_rematches, basketball_variance
from .form import SPLIT
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import inputs, paired_models

Baseline = basketball_variance.Baseline
TRIALS = {
    "openers": basketball_openers.Trial,
    "rematches": basketball_rematches.Trial,
    "variance": basketball_variance.Trial,
}


class Audit(Baseline):
    def __init__(self, *, components, **options):
        super().__init__(**options)
        self.inputs = components

    def components(self, game):
        q, a, p = super().components(game)
        self.inputs.append((q, a))
        return q, a, p


def replay(job):
    key, restart = job
    start, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else start, end)
    components = []
    alternatives = {}
    for name, trial in TRIALS.items():
        old = partial(Audit, components=components) if not alternatives else Baseline
        pair, y, years = paired_models(
            sport, seasons, cutoff, restart, old, trial, check_inputs=True
        )
        if not alternatives:
            control, actual, labels = pair[:, 0], y, years
        elif not (
            np.array_equal(control, pair[:, 0])
            and np.array_equal(actual, y)
            and np.array_equal(labels, years)
        ):
            raise ValueError("Unmatched basketball controls or outcomes")
        alternatives[name] = pair
    for i, name in enumerate(("Quick", "Adaptive")):
        candidate = np.asarray(components)[:, i].copy()
        candidate[:, [0, 2]] *= ((1 - control[:, 1]) / (candidate[:, 0] + candidate[:, 2]))[:, None]
        candidate[:, 1] = control[:, 1]
        alternatives[name] = np.stack((control, candidate), axis=1)
    return key, restart, alternatives, actual


def record(results, key, restart, pairs, y):
    slopes = {}
    for name, p in pairs.items():
        values = scores(p, y)
        slope = adjustment_slopes(p, y).mean(0)
        slopes[name] = slope[0]
        results.add(f"{key} {name}", restart, values)
        row = results.rows[-1]
        if name in TRIALS:
            with Path(__file__).with_name(f"basketball_{name}.csv").open() as stream:
                old = [r[1:10] for r in csv.reader(stream) if r[:2] == [key, row[1]]]
            if old != [row[1:]]:
                raise ValueError(f"Unexpected scores for {key} {name}")
        switched = changed_picks(p)
        row.extend(
            [
                *(f"{x:.12f}" for x in slope),
                str(switched.sum()),
                *(f"{x:g}" for x in values[switched, :, 2].sum(0)),
            ]
        )
    return slopes


def joint(recent, transfer):
    expected = {*TRIALS, "Quick", "Adaptive"}
    if recent.keys() != expected or transfer.keys() != expected:
        raise ValueError("Incomplete basketball comparison")
    return {k: recent[k] + 0.38 * transfer[k] for k in sorted(expected)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(key, r) for key in SPLIT for r in (True, False)]
    results = Comparison()
    results.rows[0].extend(
        [
            "brier_slope",
            "log_slope",
            "log_odds_slope",
            "changed_picks",
            "old_correct_changed",
            "new_correct_changed",
        ]
    )
    samples = {}
    slopes = {}
    with ProcessPoolExecutor(args.workers) as pool:
        for key, r, pairs, y in pool.map(replay, jobs):
            samples[key, r] = pairs, y
            slopes[key, r] = record(results, key, r, pairs, y)
    for r in (True, False):
        (nba, y), (wnba, v) = samples["nba", r], samples["wnba", r]
        pairs = {k: np.concatenate([nba[k], wnba[k]]) for k in nba}
        slopes["transfer", r] = record(results, "transfer", r, pairs, np.concatenate([y, v]))
    print("Joint slopes", joint(slopes["nba_recent", False], slopes["transfer", True]))
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
