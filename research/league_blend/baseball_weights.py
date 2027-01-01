"""Separate the effects of wins, margins and opponents in MLB. See baseball_weights.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp, fsum, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _clip

from .paired import Comparison, clipped_linear_bound
from .records import season_check
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels

Original, Baseline = VERSIONS["v36"]


def adjust(p, target, weight):
    if p.home == p.away:
        return p
    z = log(p.home / p.away)
    shift = _clip(weight * (target - z), min(0.20, abs(z) / 2))
    win = p.home / (p.home + p.away * exp(-shift))
    new = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
    if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
        return p
    return new


class Trial(Original):
    def __init__(self, *, variants, paths, **options):
        super().__init__(**options)
        self.variants = variants
        self.paths = paths

    def targets(self, game):
        """Return win and margin targets, each before and after adjusting for opponents."""
        scale = self._adaptive._scale
        if self._baseball is None or not scale:
            return None
        records = self._baseball
        initial = {}

        def strength(team):
            if team not in initial:
                rows = list(records._history(team, game.season))
                n = 60 + sum(row.games / div for row, div in rows)
                wins = sum(row.record / div for row, div in rows)
                margin = sum((row.margin / scale - row.venue) / div for row, div in rows)
                initial[team] = (wins / n, margin / n, n)
            return initial[team]

        def side(team):
            wins, margin, n = strength(team)
            opponents = [
                (count / div, strength(rival))
                for row, div in records._history(team, game.season)
                for rival, count in row.opponents.items()
            ]
            return (
                wins,
                margin,
                wins + fsum(w * s[0] for w, s in opponents) / n,
                margin + fsum(w * s[1] for w, s in opponents) / n,
            )

        h, v = names(game)
        if strength(h)[2] == 60 or strength(v)[2] == 60:
            return None
        home = 0 if game.neutral else 0.16
        return tuple(2 * (x - y) + home for x, y in zip(side(h), side(v), strict=True))

    def components(self, game):
        q, a, old = super().components(game)
        targets = self.targets(game)
        if targets is None:
            self.paths.append((0.0, 0.0))
            self.variants.append((old,) * 5)
            return q, a, old
        w, m, wo, mo = targets
        z = log(old.home / old.away)
        self.paths.append((((wo + mo) / 2 - z) / 8, (wo - z) / 16))
        self.variants.append(
            (old, *(adjust(old, t, 1 / 8) for t in (w, (w + m) / 2, wo, (wo + mo) / 2)))
        )
        return q, a, adjust(old, (2 * wo + mo) / 3, 3 / 16)


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    variants, paths = [], []
    pair, y, years = paired_models(
        sport,
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, variants=variants, paths=paths),
        check_inputs=True,
    )
    p = np.asarray(variants)
    if not np.allclose(p[:, -1], pair[:, 0], atol=1e-12, rtol=0):
        raise ValueError("Factor calculation does not reproduce v36")
    all_p = np.concatenate((p, pair), axis=1)
    top = all_p == all_p.max(axis=2, keepdims=True)
    if (top != top[:, :1]).any() or (all_p[:, :, 1] != all_p[:, :1, 1]).any():
        raise ValueError("Favorite or draw probability changed")
    # A draw below one third cannot become a favorite. The cap keeps
    # the same decisive favorite throughout the proposed weight range.
    if (all_p[:, :, 1] >= 1 / 3).any() or (all_p[:, :, (0, 2)] <= 1e-9).any():
        raise ValueError("Cannot use the log loss bound for this path")
    z = np.log(p[:, 0, 0] / p[:, 0, 2])
    cap = np.minimum(0.20, abs(z) / 2)
    start, step = np.asarray(paths).T
    for i in (0, 1):
        actual = np.log(pair[:, i, 0] / pair[:, i, 2])
        if not np.allclose(actual, z + np.clip(start + i * step, -cap, cap), atol=1e-12, rtol=0):
            raise ValueError("Clipped path does not reproduce the forecasts")
    win = pair[:, 0, 0] / (pair[:, 0, 0] + pair[:, 0, 2])
    gradient = np.where(y == 1, 0.0, win - (y == 0))
    path = np.column_stack((start, step, cap, gradient))
    return scores(p, y), scores(pair, y), years, path, form_labels(seasons, cutoff, restart)


def log_bound(path):
    """Lower bound on mean log loss change per unit of positive trial weight.

    A tangent at v36 bounds loss from below in decisive log odds. The
    tangent evaluated on the clipped path is piecewise linear. Divide
    by weight and take the minimum at its breakpoints and at weight one.
    """
    return clipped_linear_bound(path)


def contributions(values):
    """Average each addition over both possible orders, keeping match pairs together."""
    old, wins, mix, opponents, full = values.transpose(1, 0, 2)
    margins = ((mix - wins) + (full - opponents)) / 2
    schedule = ((opponents - wins) + (full - mix)) / 2
    return np.stack((wins - old, margins, schedule), axis=1)


def summarize(results, label, restart, data):
    variants, pair, years, path, _ = data
    improved = results.add(label, restart, pair)
    parts = contributions(variants).mean(0)
    old = variants[:, 0].mean(0)
    wins, bounds = season_check(pair, years)
    results.rows[-1].extend(
        [
            *(f"{x:.9f}" for x in old[:2]),
            *(f"{x:.12f}" for x in parts[:, :2].flat),
            *(str(x) for x in wins),
            *(f"{x:.9f}" for x in bounds[:, :2].T.flat),
            f"{log_bound(path):.12f}",
        ]
    )
    return improved


def check_control(rows):
    with Path(__file__).with_name("baseball_schedule.csv").open(newline="") as f:
        previous = list(csv.reader(f))[1:]
    for old, new in zip(previous, rows[1:], strict=True):
        if old[:3] + old[6:9] != new[:6] or old[3:5] != new[10:12]:
            raise ValueError("Baseball coverage or v35/v36 scores changed")


def run(workers, development):
    results = Comparison()
    results.rows[0].extend(
        [
            "v35_half_brier",
            "v35_log_loss",
            "wins_brier",
            "wins_log",
            "margins_brier",
            "margins_log",
            "opponents_brier",
            "opponents_log",
            "lower_brier_seasons",
            "lower_log_seasons",
            "brier_low95",
            "brier_high95",
            "log_low95",
            "log_high95",
            "log_lower_bound",
        ]
    )
    pooled = defaultdict(list)
    checks = []
    jobs = [(key, restart, development) for key in SPLIT for restart in (True, False)]
    with ProcessPoolExecutor(workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            checks.append(summarize(results, key + "-all", restart, data))
            subset = tuple(column[data[-1]] for column in data)
            summarize(results, key + "-swing", restart, subset)
            pooled[restart].append(subset)
    if not development:
        check_control(results.rows)
    for restart, blocks in pooled.items():
        data = tuple(np.concatenate(v) for v in zip(*blocks, strict=True))
        checks.append(summarize(results, "pooled-swing", restart, data))
    print("Probability checks", checks)
    return results, all(checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, passed = run(args.workers, args.development)
    if args.check:
        results.check(__file__)
        if passed:
            parser.exit(1, "Unexpected baseball decision\n")
    else:
        for row in results.rows:
            print(",".join(row))
