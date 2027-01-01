"""Test whether the initial soccer draw estimate should include home advantage."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import league_days
from statseye.gui.history import _outcome

from . import draws
from .balance import METRICS
from .paired import changed_picks
from .report import scores
from .sports import VERSIONS


def forecasts(job, models):
    group, key, seasons, cutoff, restart = job
    predictions, outcomes, prior = [], [], []
    for year, fixtures in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (model(sport="soccer", promotion=True) for model in models)
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for game in day.games:
                    quick, adaptive, before = old.components(game.contest)
                    q, a, after = new.components(game.contest)
                    if q != quick or a != adaptive:
                        raise ValueError("Control forecasts diverged")
                    if abs(before.home * after.away - before.away * after.home) > 1e-12:
                        raise ValueError("Conditional winner odds changed")
                    if (not old.draws or game.contest.neutral) and before != after:
                        raise ValueError("Unexpected change to an ineligible fixture")
                    predictions.append((before, after))
                    outcomes.append(_outcome(game.margin))
                    prior.append(old.prior)
            old.learn_day(day.games)
            new.learn_day(day.games)
    p, y = np.asarray(predictions), np.asarray(outcomes)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid forecast")
    return group, restart, key, p, y, np.asarray(prior)


def draw_scores(p, y):
    error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return np.dstack((scores(p, y), error))


def compare(job, *, models=VERSIONS["v15"]):
    group, restart, key, p, y, prior = forecasts(job, models)
    return group, restart, key, draw_scores(p, y), prior, changed_picks(p)


def row(group, history, name, v, picks):
    net = (v[:, 1, 2] - v[:, 0, 2]).sum()
    return [
        group,
        history,
        name,
        str(len(v)),
        *(f"{x:.9f}" for x in v.mean(0).flat),
        f"{net:g}",
        str(picks.sum()),
    ]


def failures(group, history, v):
    old, new = v.mean(0)
    for index in (0, 1, 3):
        if not new[index] < old[index]:
            yield (group, history, METRICS[index])


def summarize(records, development, *, control="balance.csv"):
    results = defaultdict(dict)
    histories = defaultdict(dict)
    for group, restart, key, metrics, prior, changed in records:
        if key in results[group, restart]:
            raise ValueError("Repeated division")
        results[group, restart][key] = (metrics, prior, changed)
        if key in histories[restart]:
            raise ValueError("Division in both primary and transfer samples")
        histories[restart][key] = (metrics, prior, changed)
    with Path(__file__).with_name(control).open(newline="") as f:
        controls = {
            (r["group"], r["history"], r["division"]): [
                r["games"],
                *(r[f"trial_{k}"] for k in METRICS[:3]),
                r["trial_draw_brier"] if "trial_draw_brier" in r else r["draw_brier"],
            ]
            for r in csv.DictReader(f)
            if r["group"] not in ("earlier", "pooled")
        }
    rows = [
        [
            "group",
            "history",
            "division",
            "games",
            *(f"{s}_{k}" for s in ("base", "trial") for k in METRICS),
            "net_picks",
            "changed_picks",
        ]
    ]
    issues = []
    for (group, restart), leagues in results.items():
        history = "restart" if restart else "continuous"
        print(group, history)
        draws.report({k: v[0] for k, v in leagues.items()})
        pooled = [np.concatenate(a) for a in zip(*leagues.values(), strict=True)]
        issues.extend(failures(group, history, pooled[0]))
        for key, (metrics, _, changed) in [("all", pooled), *sorted(leagues.items())]:
            result = row(group, history, key, metrics, changed)
            if not development and result[3:8] != controls.pop((group, history, key)):
                raise ValueError(f"Changed soccer control in {key}")
            rows.append(result)
    if not development and controls:
        raise ValueError("Missing benchmark divisions")
    for restart in (True, False):
        history = "restart" if restart else "continuous"
        v, n, picks = [np.concatenate(a) for a in zip(*histories[restart].values(), strict=True)]
        for name, mask in [
            ("2-19", n < 20),
            ("20-99", (n >= 20) & (n < 100)),
            ("2-99", n < 100),
            ("100+", n >= 100),
        ]:
            if not mask.any():
                raise ValueError("Missing history range")
            rows.append(row("earlier", history, name, v[mask], picks[mask]))
            if name == "2-99":
                issues.extend(failures(name, history, v[mask]))
                opening = {
                    k: values[counts < 100]
                    for k, (values, counts, _) in histories[restart].items()
                    if (counts < 100).any()
                }
                print("2-99", history)
                draws.report(opening)
    return rows, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--development", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        rows, issues = summarize(pool.map(compare, draws.jobs(args.development)), args.development)
    print("Failed comparisons", issues)
    if args.check:
        if issues:
            parser.exit(1, f"Soccer draw losses did not improve in {issues}\n")
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Soccer home advantage comparison changed\n")
    else:
        for result in rows:
            print(",".join(result))


if __name__ == "__main__":
    main()
