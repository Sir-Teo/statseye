"""Basketball forecasts after a week of close games. See workload.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .form import SPLIT, report
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, inputs, paired_models


def evaluate(job):
    key, restart, development = job
    first, cutoff, end = SPLIT[key]
    if development:
        cutoff, end = first, cutoff - 1
    sport, seasons = inputs(key, cutoff if restart else first, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, *VERSIONS["v16"])
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.15 + 1e-12).any():
        raise ValueError("Change exceeded workload cap")
    return scores(p, y), years, changed_picks(p), p[:, 0, 0] != p[:, 1, 0]


def summarize(results, key, restart, values, years, changed, affected):
    passed = report(results, key, restart, values, years)
    results.rows[-1].extend([str(changed.sum()), str(affected.sum())])
    print("Changed picks", changed.sum(), "affected", affected.sum())
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [
        (k, r, args.development)
        for k, (start, cutoff, _) in SPLIT.items()
        if not args.development or start < cutoff
        for r in (True, False)
    ]
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    transfer = defaultdict(list)
    decisions = []
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            passed = summarize(results, key, restart, *data)
            if args.development or key == "nba_recent":
                decisions.append(passed)
            else:
                values, years, changed, affected = data
                transfer[restart].append((values, [f"{key}-{y}" for y in years], changed, affected))
    for restart, blocks in transfer.items():
        data = map(np.concatenate, zip(*blocks, strict=True))
        decisions.append(summarize(results, "transfer", restart, *data))
    if not args.development:
        with Path(__file__).with_name("form.csv").open(newline="") as f:
            if [r[:6] for r in csv.reader(f)] != [r[:6] for r in results.rows]:
                raise ValueError("Basketball controls changed")
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True] * 4:
            parser.exit(1, "Unexpected basketball result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
