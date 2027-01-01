"""Evaluate run totals in baseball games at all venues and away. See baseball_runs.md."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from .baseball_quick import check_control
from .baseball_weights import log_bound
from .paired import Comparison, changed_picks
from .records import season_check
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .strength import adjusted
from .surprises import form_labels

Baseline = VERSIONS["v42"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.count = Counter()
        self.runs = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            c = g.contest
            home, away = names(c)
            for team in (None, home, away):
                self.count[c.season, team, False] += 1
                self.runs[c.season, team, False] += g.total
            if not c.neutral:
                self.count[c.season, away, True] += 1
                self.runs[c.season, away, True] += g.total

    def raw_shift(self, game):
        league = game.season, None, False
        home, away = names(game)
        if self.runs[league] < 1e-140 or not all(
            self.count[game.season, t, False] for t in (home, away)
        ):
            return 0.0
        mean = self.runs[league] / self.count[league]

        def effect(team, road):
            key = game.season, team, road
            return (self.runs[key] / mean - self.count[key]) / (40 + self.count[key])

        return sum(effect(away, r) - effect(home, r) for r in (False, True)) / 8

    def components(self, game):
        q, a, p = super().components(game)
        shift = self.raw_shift(game)
        if self.shifts is not None:
            self.shifts.append(shift)
        return q, a, adjusted(p, _clip(shift, 0.10))


def evaluate(job, *, models=(Baseline, Trial)):
    baseline, trial = models
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    shifts = []
    p, y, years = paired_models(
        sport, seasons, cutoff, restart, baseline, partial(trial, shifts=shifts), check_inputs=True
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    if not np.allclose(z[:, 1] - z[:, 0], np.clip(shifts, -0.1, 0.1), rtol=0, atol=1e-12):
        raise ValueError("Unexpected baseball adjustment")
    if (p[:, :, (0, 2)] <= 1e-9).any():
        raise ValueError("Conditional win path reaches the scoring floor")
    win = p[:, 0, 0] / (1 - p[:, 0, 1])
    gradient = np.where(y == 1, 0, win - (y == 0))
    path = np.column_stack((np.zeros(len(y)), shifts, np.full(len(y), 0.1), gradient))
    return scores(p, y), years, changed_picks(p), path, form_labels(seasons, cutoff, restart)


def run(workers, development, *, models=(Baseline, Trial), omissions=None):
    results = Comparison()
    results.rows[0].extend(
        [
            "changed_picks",
            "affected",
            "lower_brier_seasons",
            "lower_log_seasons",
            "brier_low95",
            "brier_high95",
            "log_low95",
            "log_high95",
            "correct_low95",
            "correct_high95",
            "raw_log_lower_bound",
        ]
    )
    checks = []
    picks = Counter()
    pooled = defaultdict(list)

    def report(label, restart, data):
        values, years, changed, path = data
        passed = results.add(label, restart, values)
        wins, intervals = season_check(values, years)
        results.rows[-1].extend(
            [
                str(changed.sum()),
                str((path[:, 1] != 0).sum()),
                *(str(x) for x in wins),
                *(f"{x:.9f}" for x in intervals.T.flat),
                f"{log_bound(path):.12f}",
            ]
        )
        for year in np.unique(years):
            old, new = values[years == year].sum(0)
            print(label, restart, year, *(new - old))
            if omissions is not None and (label.endswith("-all") or label == "pooled-swing"):
                omissions.add(f"{label}-without-{year}", restart, values[years != year])
        return passed

    jobs = [(key, restart, development) for key in SPLIT for restart in (True, False)]
    with ProcessPoolExecutor(workers) as pool:
        for (key, restart, _), (*data, swing) in zip(
            jobs, pool.map(partial(evaluate, models=models), jobs), strict=True
        ):
            checks.append(report(key + "-all", restart, data))
            subset = [x[swing] for x in data]
            report(key + "-swing", restart, subset)
            pooled[restart].append(subset)
            delta = data[0][:, 1, 2] - data[0][:, 0, 2]
            picks[restart, "all"] += delta.sum()
            picks[restart, "swing"] += delta[swing].sum()
    for restart, parts in pooled.items():
        checks.append(
            report("pooled-swing", restart, map(np.concatenate, zip(*parts, strict=True)))
        )
    if not development:
        check_control(results.rows)
    print("Probability checks", checks, "picks", picks)
    passed = all(checks) and min(picks.values()) >= 0
    print("Passed", passed)
    return results, checks, passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, checks, passed = run(args.workers, args.development)
    if args.check:
        results.check(__file__)
        if passed or checks != [False, False, True, True, False, False]:
            parser.exit(1, "Unexpected baseball decision\n")
    else:
        for row in results.rows:
            print(",".join(row))
