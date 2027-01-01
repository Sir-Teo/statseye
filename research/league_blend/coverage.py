"""Earlier college hosts and the appearance counts of their opponents. See coverage.md."""

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .football import CUTOFF, YEARS, college
from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS, paired_models
from .visitors import check_old


def evaluate(job):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    cutoff = min(YEARS) if development else CUTOFF
    p, y, years = paired_models(
        "college-football", seasons, cutoff, restart, *VERSIONS["v17"], check_inputs=True
    )
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.5 + 1e-12).any():
        raise ValueError("College schedule shift exceeded limit")
    return scores(p, y), years, changed_picks(p), p[:, 0, 0] != p[:, 1, 0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    decisions = []
    jobs = [(r, args.development) for r in (True, False)]
    with ProcessPoolExecutor(2) as pool:
        for (restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            values, years, changed, affected = data
            for label in ["all", *np.unique(years)]:
                mask = np.ones(len(years), bool) if label == "all" else years == label
                passed = results.add(label, restart, values[mask])
                results.rows[-1].extend([str(changed[mask].sum()), str(affected[mask].sum())])
                if label == "all":
                    decisions.append(passed)
            wins, bounds = season_check(values, years)
            print("Improved", *wins, "intervals", *bounds.flat)
    if not args.development:
        check_old(results.rows)
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True]:
            parser.exit(1, "College results no longer pass both histories\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
