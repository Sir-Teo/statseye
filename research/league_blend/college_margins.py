"""Compare college home advantage by combined scoring margins. See college_margins.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import fsum
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from .football import CUTOFF, YEARS, college
from .paired import Comparison, changed_picks, loss_slopes
from .records import season_check
from .report import scores
from .sports import VERSIONS, paired_models
from .strength import adjusted

Baseline = VERSIONS["v39"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.by_team = defaultdict(list) if sport == "college-football" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.by_team is None:
            return
        for g in games:
            c = g.contest
            h, v = names(c)
            self.by_team[c.season, h].append(g.margin)
            self.by_team[c.season, v].append(-g.margin)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if self.by_team is None or game.neutral or not scale:
            return q, a, p
        records = [self.by_team.get((game.season, t), ()) for t in names(game)]
        n = min(map(len, records))
        if n < 3:
            return q, a, p
        combined = sum(fsum(r) / (len(r) + 2) for r in records)
        shift = max(-0.3, min(0.3, 0.2 * combined / scale)) * min(1, (n - 2) / 4)
        return q, a, adjusted(p, shift)


def evaluate(job, *, models, cap):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    cutoff = min(YEARS) if development else CUTOFF
    p, y, years = paired_models(
        "college-football", seasons, cutoff, restart, *models, check_inputs=True
    )
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if (abs(shift) > cap + 1e-12).any():
        raise ValueError("Unexpected college shift")
    return p, y, years, shift


def brier_terms(p, y):
    """Split the half Brier change into a linear term and a squared step."""
    linear = loss_slopes(p, y)[:, 0]
    step = 0.5 * np.square(p[:, 1] - p[:, 0]).sum(axis=1)
    return np.column_stack((linear, step))


def check_control(rows):
    with Path(__file__).with_name("college_home.csv").open(newline="") as f:
        previous = [r[:3] + r[6:9] for r in csv.reader(f) if r[0] == "all" or r[0].isdigit()]
    if [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()] != previous:
        raise ValueError("College control or coverage changed")


def compare(
    source, description, models, cap, expected, *, diagnostic=None, require_more_picks=False
):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    decisions = []
    jobs = [(r, args.development) for r in (True, False)]
    replay = partial(evaluate, models=models, cap=cap)
    histories = []
    with ProcessPoolExecutor(2) as pool:
        for (restart, _), data in zip(jobs, pool.map(replay, jobs), strict=True):
            histories.append(data)
            p, y, years, shift = data
            values = scores(p, y)
            terms = brier_terms(p, y)
            if not np.allclose(terms.sum(1), values[:, 1, 0] - values[:, 0, 0], rtol=0, atol=1e-12):
                raise ValueError("College half Brier decomposition failed")
            changed = changed_picks(p)
            affected = abs(shift) > 1e-12
            groups = {"all": np.ones(len(years), bool)}
            groups.update({year: years == year for year in np.unique(years)})
            groups.update(raised=shift > 1e-12, lowered=shift < -1e-12)
            for label, mask in groups.items():
                passed = results.add(label, restart, values[mask])
                results.rows[-1].extend([str(changed[mask].sum()), str(affected[mask].sum())])
                if label == "all":
                    if require_more_picks:
                        gain = (values[:, 1, 2] - values[:, 0, 2]).sum()
                        passed = passed and bool(gain > 0)
                    decisions.append(passed)
                if label in ("all", "raised", "lowered"):
                    print("Brier terms", label, *terms[mask].mean(0))
                if label in ("raised", "lowered"):
                    print(
                        "Mean home predictions",
                        *p[mask, :, 0].mean(0),
                        "actual",
                        (y[mask] == 0).mean(),
                    )
            wins, bounds = season_check(values, years)
            print("Improved", *wins, "intervals", *bounds.flat)
    if diagnostic:
        diagnostic(*histories)
    if not args.development:
        check_control(results.rows)
    print("Required comparisons", decisions)
    if args.check:
        results.check(source)
        if decisions != expected:
            parser.exit(1, "Unexpected college decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    compare(__file__, __doc__, (Baseline, Trial), 0.30, [False, False])
