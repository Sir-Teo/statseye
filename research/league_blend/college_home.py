"""Test home advantage after all-home college starts. See college_home.md."""

import argparse
import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import exp
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from .football import CUTOFF, YEARS, college
from .paired import Comparison, VerifyTrial, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS, paired_models

Baseline, Current = VERSIONS["v32"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "college-football"
        self.played = Counter()
        self.hosted = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            home, away = names(c)
            self.played[c.season, home] += 1
            self.played[c.season, away] += 1
            if not c.neutral:
                self.hosted[c.season, home] += 1

    def components(self, game):
        q, a, p = super().components(game)
        if not self.enabled or game.neutral:
            return q, a, p
        teams = [(game.season, t) for t in names(game)]
        if not all(self.played[t] for t in teams):
            return q, a, p
        count = sum(self.hosted[t] == self.played[t] for t in teams)
        if not count:
            return q, a, p
        win = p.home / (p.home + p.away * exp(min(0.4, 0.25 * count)))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def evaluate(job):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    cutoff = min(YEARS) if development else CUTOFF
    p, y, years = paired_models(
        "college-football", seasons, cutoff, restart, Baseline, Verified, check_inputs=True
    )
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if not np.isin(shift.round(12), (0, -0.25, -0.40)).all():
        raise ValueError("Unexpected college shift")
    affected = p[:, 0, 0] != p[:, 1, 0]
    print(
        "Restart" if restart else "Continuous",
        "mean home predictions",
        *p[affected, :, 0].mean(0),
        "actual",
        (y[affected] == 0).mean(),
        flush=True,
    )
    return scores(p, y), years, changed_picks(p), affected


def check_control(rows):
    with Path(__file__).with_name("college_mix.csv").open(newline="") as f:
        previous = [r[:3] + r[6:9] for r in csv.reader(f) if r[0] == "all" or r[0].isdigit()]
    if [r[:6] for r in rows[1:] if r[0] != "affected"] != previous:
        raise ValueError("College control or coverage changed")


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
            for label in ["all", *np.unique(years), "affected"]:
                mask = (
                    np.ones(len(years), bool)
                    if label == "all"
                    else affected
                    if label == "affected"
                    else years == label
                )
                passed = results.add(label, restart, values[mask])
                results.rows[-1].extend([str(changed[mask].sum()), str(affected[mask].sum())])
                if label == "all":
                    decisions.append(passed)
            wins, bounds = season_check(values, years)
            print("Improved", *wins, "intervals", *bounds.flat)
    if not args.development:
        check_control(results.rows)
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True]:
            parser.exit(1, "College home adjustment did not reproduce\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
