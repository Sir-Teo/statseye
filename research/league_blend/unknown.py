"""Paired automatic draw evaluations for Other. See unknown.md and spacing.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.gui.history import _outcome

from .records import season_check
from .replay import jobs as archive_jobs
from .report import EXPECTED, scores
from .sports import SEASONS, VERSIONS, inputs

SEEDS = {"development": range(48), "validation": range(600, 648), "fresh": range(1200, 1392)}
SPACING_SEEDS = {**SEEDS, "additional": range(7200, 7584)}
HISTORIES = {"restart": (33720, 0.250792), "continuous": (34043, 0.246490)}


def replay(
    seasons,
    cutoff,
    restart,
    *,
    minimum=2,
    recent=(),
    opening=False,
    version="v10",
    trial=None,
    control_factory=None,
):
    """Fit both versions independently, or apply a forecast-only trial to one fit."""
    rows, predictions = [], []
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            if trial is None:
                control, candidate = (model(sport="other") for model in VERSIONS[version])
            else:
                control = (control_factory or VERSIONS[version][1])(sport="other")
                candidate = None
        days = defaultdict(list)
        for game in games:
            days[game["date"]].append(game)
        for day in league_days(days):
            if opening and control.prior >= 100:
                break
            if year >= cutoff and control.prior >= minimum and control.prior > control.draws:
                for g in day.games:
                    c = g.contest
                    q, a, old = control.components(c)
                    if trial is None:
                        quick, adaptive, new = candidate.components(c)
                        if (quick, adaptive) != (q, a):
                            raise ValueError("Component forecasts changed")
                    else:
                        new = trial(control, c, old)
                    if abs(old.home * new.away - new.home * old.away) > 1e-12:
                        raise ValueError("Conditional odds changed")
                    jump = any((day.date, name) in recent for name in any_sport.names(c))
                    rows.append((control.prior, control.draws, jump, _outcome(g.margin)))
                    predictions.append((old, new))
            control.learn_day(day.games)
            if candidate is not None:
                candidate.learn_day(day.games)
    p = np.asarray(predictions)
    if (
        not len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Missing games or invalid probabilities")
    return np.asarray(rows), p


def evaluate(job, *, version="v10", seeds=SEEDS, trial=None, control_factory=None):
    run = partial(replay, version=version, trial=trial, control_factory=control_factory)
    mode, key = job
    if mode in seeds:
        games, recent = league(key)
        group = key
        meta, p = run({0: games}, 0, False, minimum=20, recent=recent)
    elif mode in ("opening", "pairs", "full"):
        name, _, years = key
        group = "nba" if name == "nba_recent" else name
        _, seasons = inputs(name, years[0], years[-1])
        if list(seasons) != list(years) or not all(seasons.values()):
            raise ValueError("Unexpected season coverage")
        opening = mode == "opening"
        meta, p = run(seasons, years[0], False, minimum=2 if opening else 20, opening=opening)
    else:
        first, cutoff, end = SEASONS[key]
        group, seasons = inputs(key, cutoff if mode == "restart" else first, end)
        meta, p = run(seasons, cutoff, mode == "restart")
    y = meta[:, -1]
    draw = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    favorites = p == p.max(axis=2, keepdims=True)
    changed = np.any(favorites[:, 0] != favorites[:, 1], axis=1)
    return mode, group, np.column_stack((meta, changed)), np.dstack((scores(p, y), draw))


def report(mode, groups, *, seeds=SEEDS, rows=None):
    meta = np.concatenate([m for _, m, _ in groups])
    values = np.concatenate([v for _, _, v in groups])
    labels = np.concatenate([np.repeat(key, len(m)) for key, m, _ in groups])
    n, draws, jump, y, changed = meta.T

    def line(name, mask):
        data = values[mask]
        if len(data):
            scores = [mode, name, str(len(data)), *(f"{x:.9f}" for x in data.mean(0).flat)]
            picks = str((data[:, 1, 2] - data[:, 0, 2]).sum())
            swaps = str(changed[mask].sum())
            print(*scores, "picks", picks, "changed", swaps, flush=True)
            if rows is not None:
                rows.append([*scores, picks, swaps])

    line("all", n >= 2)
    line("2-19", n < 20)
    line("20-99", (n >= 20) & (n < 100))
    line("100+", n >= 100)
    line("before-first-draw", draws == 0)
    line("first-draw", (draws == 0) & (y == 1))
    if mode in seeds:
        line("stable", labels % 2 == 0)
        line("after-jump", jump == 1)
    elif mode in ("opening", "pairs", "full"):
        line("without-mlb", labels != "mlb")
    else:
        for sport in np.unique(labels):
            line(sport, labels == sport)
    wins, interval = season_check(values[:, :, :3], labels)
    print(mode, "better groups", *wins, "paired intervals", *interval.flat)
    return len(values), len(np.unique(labels)), values.mean(0)


def check(results):
    if set(results) != HISTORIES.keys() | SEEDS.keys():
        raise ValueError("Missing comparison")
    for mode, (n, groups, means) in results.items():
        if not np.isfinite(means).all():
            raise ValueError(f"Non-finite scores for {mode}")
        old, new = means
        if mode in SEEDS:
            if (n, groups) != (EXPECTED[mode], len(SEEDS[mode])):
                raise ValueError(f"Unexpected simulation coverage for {mode}")
        else:
            if (n, round(old[0], 6)) != HISTORIES[mode] or groups != 8:
                raise ValueError(f"Historical control changed for {mode}")
            if new[2] < old[2] or not new[3] < old[3]:
                raise ValueError(f"Draw error or pick check failed for {mode}")
        if mode != "development" and not (new[:2] < old[:2]).all():
            raise ValueError(f"Probability losses failed for {mode}")


def check_control(mode, labels, values, *, version):
    with Path(__file__).with_name(f"{version}-generic.csv").open() as f:
        expected = {row["sport"]: row for row in csv.DictReader(f) if row["history"] == mode}
    if set(labels) != expected.keys() or len(values) != HISTORIES[mode][0]:
        raise ValueError("Changed sport coverage")
    for sport, row in expected.items():
        sample = values[labels == sport, 0]
        metrics = [float(row[k]) for k in ("half_brier", "log_loss", "correct")]
        if len(sample) != int(row["games"]) or not np.array_equal(sample.mean(0).round(7), metrics):
            raise ValueError(f"Changed {version} forecasts for {sport} {mode}")


def check_spacing(results):
    if results.keys() != HISTORIES.keys() | SPACING_SEEDS.keys():
        raise ValueError("Missing history or simulated leagues")
    for mode, groups in results.items():
        labels = np.concatenate([np.repeat(key, len(m)) for key, m, _ in groups])
        values = np.concatenate([v for _, _, v in groups])
        if not np.isfinite(values).all():
            raise ValueError(f"Invalid scores for {mode}")
        old, new = values.mean(0)
        if mode in HISTORIES:
            check_control(mode, labels, values[:, :, :3], version="v11")
            if new[2] < old[2] or new[3] >= old[3]:
                raise ValueError(f"Top picks or draw error failed for {mode}")
        else:
            unique, counts = np.unique(labels, return_counts=True)
            if list(unique) != list(SPACING_SEEDS[mode]) or not (counts == 336).all():
                raise ValueError(f"Unexpected league coverage in {mode}")
        if mode != "development" and not (new[:2] < old[:2]).all():
            raise ValueError(f"Probability check failed for {mode}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--version", choices=("v10", "v12", "v13"), default="v10")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--check", action="store_true", help="Require all evaluation samples to pass"
    )
    action.add_argument("--archive", action="store_true", help="Additional 213-season diagnostic")
    args = parser.parse_args()
    if args.version == "v13" and not args.archive:
        parser.error("Use --archive for v13 here, or run research.league_blend.width --check")
    seeds = SPACING_SEEDS if args.version == "v12" else SEEDS
    if args.archive:
        jobs = [
            (mode, job)
            for mode in ("full", "pairs", "opening")
            for job in archive_jobs("continuous" if mode == "full" else mode)
        ]
    else:
        jobs = [(mode, key) for mode in HISTORIES for key in SEASONS]
        jobs += [(mode, key) for mode, bank in seeds.items() for key in bank]
    results = defaultdict(list)
    run = partial(evaluate, version=args.version, seeds=seeds)
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, key, meta, values in pool.map(run, jobs):
            results[mode].append((key, meta, values))
    print(
        "Mode, sample, games, control and trial half Brier, log loss, correct, draw Brier, net picks"
    )
    summaries = {mode: report(mode, groups, seeds=seeds) for mode, groups in results.items()}
    if args.archive:
        expected = {
            "full": EXPECTED["continuous"],
            "pairs": EXPECTED["pairs"],
            "opening": EXPECTED["2-19"] + EXPECTED["20-99"],
        }
        if summaries.keys() != expected.keys():
            raise ValueError("Missing history")
        for mode, (n, groups, _) in summaries.items():
            if groups != 13 or n != expected[mode]:
                raise ValueError(f"Unexpected archive sample for {mode}: {n}, {groups}")
        opening = np.concatenate([m for _, m, _ in results["opening"]])
        if (opening[:, 0] < 20).sum() != EXPECTED["2-19"]:
            raise ValueError("Unexpected opening count")
    elif args.check:
        if args.version == "v12":
            check_spacing(results)
        else:
            check(summaries)
        print("All draw comparisons passed")


if __name__ == "__main__":
    main()
