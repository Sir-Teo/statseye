"""Compare v11 with a weight determined by agreement on the favorite."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import copy
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _logit, _win

from .records import season_check
from .report import scores
from .shifts import BANKS
from .sports import SEASONS, VERSIONS, inputs
from .unknown import HISTORIES, check_control

SAMPLES = {**BANKS, "new": range(6000, 6384)}
SAMPLES["pooled"] = (*BANKS["validation"], *BANKS["fresh"])


def weight(quick, adaptive):
    if quick * adaptive <= 0:
        return 0.10
    return 0.10 + 0.20 * min(1.0, min(abs(quick), abs(adaptive)) / 0.05)


def compare(model, game):
    q, a, old = model.components(game)
    match = model._match(game)
    if not min(match.seen):
        return old, old
    # Only the last adjustment changes. Share the pregame ratings and
    # calibration statistics without touching the model used to learn.
    trial = copy(model._mix)
    w = weight(_logit(_win(q)), _logit(_win(a)))
    trial.profile = trial.profile._replace(recalibration_weight=w)
    return old, trial.forecast(match)


def replay(
    seasons, cutoff, restart, *, minimum=2, recent=(), factory=VERSIONS["v11"][1], predict=compare
):
    rows, predictions = [], []
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model = factory(sport="other")
        days = defaultdict(list)
        for game in games:
            days[game["date"]].append(game)
        for day in league_days(days):
            if year >= cutoff and model.prior >= minimum and model.prior > model.draws:
                for g in day.games:
                    predictions.append(predict(model, g.contest))
                    names = any_sport.names(g.contest)
                    shifted = any((day.date, name) in recent for name in names)
                    rows.append((shifted, _outcome(g.margin)))
            model.learn_day(day.games)
    p = np.asarray(predictions)
    if (
        not len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
        or (p[:, 0, 1] != p[:, 1, 1]).any()
    ):
        raise ValueError("Invalid probabilities or changed draw forecast")
    return np.asarray(rows), p


def evaluate(job):
    mode, key = job
    if mode in HISTORIES:
        first, cutoff, end = SEASONS[key]
        label, seasons = inputs(key, cutoff if mode == "restart" else first, end)
        meta, p = replay(seasons, cutoff, mode == "restart")
    else:
        games, recent = league(key)
        label = key
        meta, p = replay({0: games}, 0, False, minimum=20, recent=recent)
    return mode, label, meta[:, 0], scores(p, meta[:, 1])


def passes(delta, *, history=False, stable=False):
    brier, loss, picks = delta
    return brier < 0 and loss < 0 and (not history or picks >= 0) and (not stable or picks > 0)


def report(mode, groups, rows, *, control="v11", samples=SAMPLES):
    labels = np.concatenate([np.repeat(k, len(m)) for k, m, _ in groups])
    shifted = np.concatenate([m for _, m, _ in groups])
    values = np.concatenate([v for _, _, v in groups])
    masks = {"all": np.ones(len(values), dtype=bool)}
    history = mode in HISTORIES
    if history:
        if control:
            check_control(mode, labels, values, version=control)
        for key in np.unique(labels):
            masks[key] = labels == key
    else:
        unique, counts = np.unique(labels, return_counts=True)
        if list(unique) != list(samples[mode]) or not (counts == 336).all():
            raise ValueError(f"Changed simulation coverage for {mode}")
        masks.update(stable=labels % 2 == 0, shifted=shifted > 0)
    passed = True
    for name, mask in masks.items():
        v = values[mask]
        if not len(v):
            raise ValueError(f"Missing {name} for {mode}")
        delta = (v[:, 1] - v[:, 0]).sum(0)
        metrics = [f"{x:.9f}" for x in v.mean(0).flat]
        rows.append([mode, name, str(len(v)), *metrics, f"{delta[2]:g}"])
        print(*rows[-1])
        if not history or name == "all":
            wins, interval = season_check(v, labels[mask])
            ok = passes(delta, history=history, stable=name == "stable")
            print(mode, name, "pass", ok, "improved", *wins, "intervals", *interval.flat)
            passed &= ok
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true", help="Verify the recorded comparison")
    args = parser.parse_args()
    jobs = [(mode, key) for mode in HISTORIES for key in SEASONS]
    jobs += [(mode, seed) for mode, seeds in SAMPLES.items() if mode != "pooled" for seed in seeds]
    results = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, label, meta, values in pool.map(evaluate, jobs):
            results[mode].append((label, meta, values))
    results["pooled"] = results["validation"] + results["fresh"]
    columns = [
        f"{model}_{metric}"
        for model in ("v11", "trial")
        for metric in ("half_brier", "log_loss", "correct")
    ]
    rows = [["sample", "group", "games", *columns, "net_picks"]]
    print(*rows[0])
    checks = {k: report(k, groups, rows) for k, groups in results.items()}
    passed = all(checks[k] for k in (*HISTORIES, "pooled", "additional", "new"))
    print("Adopt agreement rule", passed)
    if args.check:
        with Path(__file__).with_suffix(".csv").open() as f:
            if rows != list(csv.reader(f)) or passed:
                parser.exit(1, "Changed comparison or decision\n")


if __name__ == "__main__":
    main()
