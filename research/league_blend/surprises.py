"""Compare basketball results with pregame expectations. See surprises.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye import any_sport
from statseye.adaptive import league_days
from statseye.gui.league import _Form

from . import archive
from .form import SPLIT
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .workload import summarize

Baseline, Trial = VERSIONS["v19"]


def form_labels(seasons, cutoff, restart):
    flags = []
    prior = wins = 0
    for year in sorted(seasons):
        if restart:
            prior = wins = 0
        form = _Form()
        days = defaultdict(list)
        for row in seasons[year]:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and prior >= 2 and wins:
                for g in day.games:
                    c = g.contest
                    flags.append(form.swung(c.season, *any_sport.names(c)))
            form.learn(day.games)
            prior += len(day.games)
            wins += sum(g.margin != 0 for g in day.games)
    return np.asarray(flags, dtype=bool)


def evaluate(job, *, models=(Baseline, Trial), cap=0.20, affected_tolerance=0.0):
    key, restart, development = job
    first, cutoff, end = SPLIT[key]
    if development:
        cutoff, end = first, cutoff - 1
    sport, seasons = inputs(key, cutoff if restart else first, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, *models, check_inputs=True)
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > cap + 1e-12).any():
        raise ValueError("Change exceeded limit")
    flags = form_labels(seasons, cutoff, restart)
    return (
        scores(p, y),
        np.array([f"{key}-{yr}" for yr in years]),
        changed_picks(p),
        abs(p[:, 0, 0] - p[:, 1, 0]) > affected_tolerance,
        flags,
    )


def check_control(rows):
    with Path(__file__).with_name("workload.csv").open(newline="") as f:
        expected = [r[:3] + r[6:9] for r in list(csv.reader(f))[1:]]
    if [r[:6] for r in rows[1:] if not r[0].endswith("-swing")] != expected:
        raise ValueError("Basketball controls changed")


def report(results, key, restart, data):
    *all_games, flags = data
    passed = summarize(results, key, restart, *all_games)
    summarize(results, key + "-swing", restart, *(v[flags] for v in all_games))
    return passed


def archive_block(job, *, models=(Baseline, Trial), keep_favorites=False):
    history, restart = job
    _, league, _, meta, values = archive.compare(
        job, reference=models[0], model_type=models[1], keep_favorites=keep_favorites
    )
    name = f"{league}-{min(history.years)}-{max(history.years)}"
    return name, restart, values[:, 2:], meta[:, 2].astype(bool)


def by_history(
    workers, models=(Baseline, Trial), snapshots=(("v16", 3), ("v19", 6)), *, keep_favorites=False
):
    histories = [h for h in archive.inventory(Path(".data")) if h.sport == "basketball"]
    jobs = [(h, restart) for h in histories for restart in (True, False)]
    results = Comparison()
    pooled = defaultdict(list)
    run = partial(archive_block, models=models, keep_favorites=keep_favorites)
    with ProcessPoolExecutor(workers) as pool:
        for name, restart, pair, flags in pool.map(run, jobs):
            results.add(name, restart, pair)
            results.add(name + "-swing", restart, pair[flags])
            pooled[restart].append(pair)
    decisions = [
        results.add("basketball", restart, np.concatenate(pairs))
        for restart, pairs in pooled.items()
    ]
    check_archive(results.rows[-2:], snapshots)
    return results, decisions


def check_archive(rows, snapshots):
    if len(rows) != 2 or {r[1] for r in rows} != {"restart", "continuous"}:
        raise ValueError("Missing basketball history")
    for version, offset in snapshots:
        with Path(__file__).with_name(f"archive-{version}.csv").open(newline="") as f:
            expected = {r[0]: r[2:] for r in csv.reader(f) if r[1] == "Blend"}
        for row in rows:
            n, *metrics = expected[row[1] + " basketball"]
            if n != row[2] or any(
                abs(float(a) - float(b)) > 5.1e-8
                for a, b in zip(metrics, row[offset : offset + 3], strict=True)
            ):
                raise ValueError("Archive basketball score mismatch")


def run_samples(
    workers, development, models=(Baseline, Trial), cap=0.20, *, affected_tolerance=0.0
):
    run = partial(evaluate, models=models, cap=cap, affected_tolerance=affected_tolerance)
    jobs = [
        (k, r, development)
        for k, (start, cutoff, _) in SPLIT.items()
        if not development or start < cutoff
        for r in (True, False)
    ]
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    transfer = defaultdict(list)
    decisions = []
    with ProcessPoolExecutor(workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(run, jobs), strict=True):
            passed = report(results, key, restart, data)
            if development or key == "nba_recent":
                decisions.append(passed)
            else:
                transfer[restart].append(data)
    for restart, blocks in transfer.items():
        data = map(np.concatenate, zip(*blocks, strict=True))
        decisions.append(report(results, "transfer", restart, data))
    return results, decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--archive", action="store_true", help="Break down the wider archive by source"
    )
    args = parser.parse_args()
    if args.archive:
        return by_history(args.workers)
    results, decisions = run_samples(args.workers, args.development)
    if not args.development:
        check_control(results.rows)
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
