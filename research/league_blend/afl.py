"""Test updated opponent ratings in Australian football. See afl.md."""

import argparse
import csv
from pathlib import Path

import numpy as np

from statseye.football_ratings import CollegeRatings, FootballOdds

from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models

Baseline = VERSIONS["v19"][1]


class Ratings(CollegeRatings):
    carry = 0.80
    slope = 2.0

    def odds(self, game, scale, seen):
        if not min(seen):
            return None
        return FootballOdds(self.rating(game, scale), 0.25, 0.0)


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        if sport == "australian-football":
            self._football = Ratings()


def evaluate(results, seasons, cutoff, restart, *, models=(Baseline, Trial), preserve=False):
    p, y, years = paired_models(
        "australian-football", seasons, cutoff, restart, *models, check_inputs=True
    )
    passed, _ = summarize(results, restart, p, y, years, preserve=preserve)
    return passed


def summarize(results, restart, p, y, years, *, preserve=False, groups=None):
    values = scores(p, y)
    changed = changed_picks(p)
    if preserve:
        z = np.log(p[:, :, 0] / p[:, :, 2])
        limit = np.minimum(0.15, abs(z[:, 0]) / 2)
        if changed.any() or (abs(z[:, 1] - z[:, 0]) > limit + 1e-12).any():
            raise ValueError("Changed an AFL favorite or exceeded the odds limit")
    affected = np.any(abs(p[:, 1] - p[:, 0]) > 1e-12, axis=1)
    masks = {"all": np.ones(len(y), bool)}
    masks.update({year: years == year for year in np.unique(years)})
    for label, mask in (masks | (groups or {})).items():
        ok = results.add(label, restart, values[mask])
        results.rows[-1].extend([str(changed[mask].sum()), str(affected[mask].sum())])
        if label == "all":
            passed = ok
    wins, bounds = season_check(values, years)
    print("Improved", *wins, "intervals", *bounds.flat)
    return passed, values[:, 1, 2].sum() - values[:, 0, 2].sum()


def check_control(rows):
    with Path(__file__).with_name("rare_draws.csv").open(newline="") as f:
        expected = [r[:6] for r in csv.reader(f) if r[0] not in ("before", "after")]
    if [r[:6] for r in rows] != expected:
        raise ValueError("Unexpected v19 AFL scores")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["afl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("afl", first, last)
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    passed = [evaluate(results, seasons, cutoff, r) for r in (True, False)]
    if not args.development:
        check_control(results.rows)
    print("Passed", passed)
    if args.check:
        results.check(__file__)
        if passed != [True, False]:
            parser.exit(1, "Unexpected AFL decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
