"""Test soccer win odds based on earlier team appearances. See soccer_mix.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.league_blend import _clip, _logit, _win

from . import draws
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v19"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._soccer = sport == "soccer"

    def components(self, game):
        q, a, p = super().components(game)
        if not self._soccer:
            return q, a, p
        m = self._match(game)
        n = min(m.seen)
        if not n or m.margin_logit is None:
            return q, a, p
        w = n / (n + 20)
        target = (1 - w) * m.margin_logit + w * (_logit(_win(q)) + _logit(_win(a))) / 2
        shift = _clip(0.15 * (target - log(p.home / p.away)), 0.25)
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def earlier(seasons, cutoff, restart):
    counts = []
    prior = wins = 0
    for year, fixtures in sorted(seasons.items()):
        if restart:
            prior = wins = 0
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and prior >= 2 and wins:
                counts.extend([prior] * len(day.games))
            prior += len(day.games)
            wins += sum(g.margin != 0 for g in day.games)
    return np.asarray(counts)


def evaluate(job, *, models=(Baseline, Trial)):
    _, _, seasons, cutoff, restart = job
    p, y, _ = paired_models("soccer", seasons, cutoff, restart, *models, check_inputs=True)
    return comparison(job, p, y)


def comparison(job, p, y):
    group, key, seasons, cutoff, restart = job
    prior = earlier(seasons, cutoff, restart)
    if (
        len(p) != len(prior)
        or (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.25 + 1e-12).any()
    ):
        raise ValueError("Unexpected coverage or shift in soccer odds")
    error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return group, restart, key, np.dstack((scores(p, y), error)), prior, changed_picks(p)


def summarize(records, development, *, control="draw_edge.csv", check_picks=False):
    groups = defaultdict(dict)
    for group, restart, key, values, n, changed in records:
        if key in groups[group, restart]:
            raise ValueError("Duplicate division")
        groups[group, restart][key] = (values, n, changed)
    with Path(__file__).with_name(control).open(newline="") as f:
        controls = {}
        for row in csv.DictReader(f):
            key = row["group"], row["history"], row["division"]
            if key in controls:
                raise ValueError("Duplicate soccer control")
            controls[key] = [
                row["games"],
                row["trial_half_brier"],
                row["trial_log_loss"],
                row["trial_correct"],
                row["trial_draw_brier"] if "trial_draw_brier" in row else row["draw_brier"],
            ]
    check_pool = any(k[0] == "pooled" for k in controls)
    results = Comparison()
    results.rows[0][:1] = ["group", "division"]
    results.rows[0].extend(["changed_picks", "draw_brier"])
    failures = []

    def add(group, key, restart, v, picks, required):
        ok = results.add(key, restart, v[:, :, :3])
        row = results.rows[-1]
        row.insert(0, group)
        row.extend([str(picks.sum()), f"{v[:, 0, 3].mean():.9f}"])
        if group == "pooled":
            if v[:, 1, 2].sum() < v[:, 0, 2].sum():
                failures.append((group, "correct", row[2]))
        if not development and (group != "pooled" or check_pool):
            index = group, row[2], key
            if [*row[3:7], row[-1]] != controls.pop(index, None):
                raise ValueError(f"Unexpected control for {group} {key}")
        if required and not ok:
            failures.append((group, key, row[2]))

    for restart in (True, False):
        divisions = {}
        for (group, reset), leagues in groups.items():
            if reset != restart:
                continue
            if divisions.keys() & leagues.keys():
                raise ValueError("Overlapping divisions")
            divisions.update(leagues)
            print(group)
            draws.report({k: v[0] for k, v in leagues.items()})
            for k, (v, _, changed) in sorted(leagues.items()):
                add(group, k, restart, v, changed, False)
            v, _, changed = (np.concatenate(items) for items in zip(*leagues.values(), strict=True))
            add(group, "all", restart, v, changed, True)
        v, n, changed = (np.concatenate(items) for items in zip(*divisions.values(), strict=True))
        if check_picks:
            print("All divisions", "restart" if restart else "continuous")
            draws.report({k: divisions[k][0] for k in sorted(divisions)})
            add("pooled", "all", restart, v, changed, False)
        for key, mask in [
            ("2-19", n < 20),
            ("20-99", (n >= 20) & (n < 100)),
            ("2-99", n < 100),
            ("100+", n >= 100),
        ]:
            add("earlier", key, restart, v[mask], changed[mask], key == "2-99")
            if key == "2-99":
                print("Short histories", "restart" if restart else "continuous")
                draws.report(
                    {
                        k: values[prior < 100]
                        for k, (values, prior, _) in divisions.items()
                        if (prior < 100).any()
                    }
                )
    if not development and controls:
        raise ValueError("Missing divisions or history ranges")
    return results, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        results, failures = summarize(
            pool.map(evaluate, draws.jobs(args.development)), args.development
        )
    print("Failed comparisons", failures)
    if args.check:
        results.check(__file__)
        if failures != [("earlier", "2-99", "restart")]:
            parser.exit(1, "Unexpected soccer decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
