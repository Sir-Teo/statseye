"""Separate venue history from baseline history on common fixtures. See afl_venue.md."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

from .afl_venue import Baseline, Trial
from .paired import Comparison
from .report import scores
from .sports import SEASONS, _outcome, inputs, league_days
from .strength import adjusted


def compare():
    first, cutoff, last = SEASONS["afl"]
    sport, seasons = inputs("afl", first, last)
    carry = Trial(sport=sport)
    common = []
    extra = []
    for year in sorted(seasons):
        fresh = Trial(sport=sport)
        days = defaultdict(list)
        for row in seasons[year]:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff:
                for result in day.games:
                    game = result.contest
                    y = _outcome(result.margin)
                    c = Baseline.components(carry, game)[2]
                    v = carry.shift(game)
                    if fresh.prior < 2 or fresh.prior == fresh.draws:
                        extra.append((y, c, adjusted(c, v)))
                        continue
                    r = Baseline.components(fresh, game)[2]
                    u = fresh.shift(game)
                    common.append(
                        (y, r, adjusted(r, u), adjusted(r, v), c, adjusted(c, u), adjusted(c, v))
                    )
            carry.learn_day(day.games)
            if year >= cutoff:
                fresh.learn_day(day.games)

    y, *predictions = zip(*common, strict=True)
    values = scores(np.asarray(predictions).transpose(1, 0, 2), np.asarray(y))
    y, before, after = zip(*extra, strict=True)
    opening = scores(np.stack((before, after), axis=1), np.asarray(y))
    results = Comparison()
    for restart, i in ((True, 0), (False, 3)):
        for label, j in (("restart estimate", 1), ("continuous estimate", 2)):
            results.add(label, restart, values[:, [i, i + j]])
    results.add("continuous only", False, opening)
    results.add("all", False, np.concatenate([values[:, [3, 5]], opening]))

    with Path(__file__).with_name("afl_venue.csv").open(newline="") as stream:
        main = [row[1:10] for row in csv.reader(stream) if row[0] == "all"]
    if [results.rows[j][1:] for j in (1, -1)] != main:
        raise ValueError("Venue history decomposition did not reproduce the fixed trial")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = compare()
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))
