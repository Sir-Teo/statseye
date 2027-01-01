"""Test two changes in conditional win odds using the same v10 forecasts."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log

import numpy as np

from research.adaptive.simulation import league
from statseye import any_sport
from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _clip, _logit, _win

from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs
from .unknown import HISTORIES, SEEDS, check_control

BANKS = {**SEEDS, "additional": range(4800, 5184)}


def candidates(model, game):
    """Apply both adjustments to the same pre-result forecast. Never feed them back."""
    quick, adaptive, base = model.components(game)
    m = model._match(game)
    if not min(m.seen):
        return base, base, base
    calibration = model._mix.calibration
    mass = (1 - 0.5 ** ((m.prior - m.draws) / 2000)) / (1 - 0.5 ** (1 / 2000))
    signal = (calibration.ss + calibration.slope + 4) / (mass + 60)
    share = min(1, max(0, (signal - 0.03) / 0.09))
    target = (1 - share) * _logit(_win(quick)) + share * _logit(_win(adaptive))
    z = log(base.home / base.away)

    def adjust(weight):
        delta = _clip(weight * (target - z), 0.25)
        if delta == 0:
            return base
        win = 1 / (1 + exp(-z - delta))
        return Chances((1 - base.draw) * win, base.draw, (1 - base.draw) * (1 - win))

    trend = min(1, abs(model._mix._trend(m)))
    return base, adjust(0.20), adjust(0.20 + 0.10 * trend)


def replay(seasons, cutoff, restart, *, minimum=2, recent=()):
    rows, predictions = [], []
    # All four simulated teams change on the same date, then play once
    # per round. These evaluation labels never enter model state.
    rounds = {date: i for i, date in enumerate(sorted({date for date, _ in recent}), 1)}
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model, current = (cls(sport="other") for cls in VERSIONS["v11"])
        days = defaultdict(list)
        for game in games:
            days[game["date"]].append(game)
        for day in league_days(days):
            if year >= cutoff and model.prior >= minimum and model.prior > model.draws:
                for g in day.games:
                    old, fixed, extra = candidates(model, g.contest)
                    q, a, implemented = current.components(g.contest)
                    match = model._match(g.contest)
                    if (q, a) != (match.quick, match.adaptive):
                        raise ValueError("Changed input forecasts")
                    if abs(fixed.home - implemented.home) > 1e-12 or fixed.draw != implemented.draw:
                        raise ValueError("Fixed adjustment differs from implementation")
                    if not min(match.seen) and implemented != old:
                        raise ValueError("Changed a debut forecast")
                    predictions.append((old, implemented, extra))
                    names = any_sport.names(g.contest)
                    shifted = any((day.date, name) in recent for name in names)
                    step = rounds[day.date] if shifted else 0
                    rows.append((model.prior, step, _outcome(g.margin)))
            model.learn_day(day.games)
            current.learn_day(day.games)
    p = np.asarray(predictions)
    if (
        not len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Bad probabilities")
    if (p[:, :, 1] != p[:, :1, 1]).any():
        raise ValueError("Draw changed")
    return np.asarray(rows), p


def evaluate(job):
    mode, key = job
    if mode in BANKS:
        games, recent = league(key)
        label = key
        meta, p = replay({0: games}, 0, False, minimum=20, recent=recent)
    else:
        first, cutoff, end = SEASONS[key]
        label, seasons = inputs(key, cutoff if mode == "restart" else first, end)
        meta, p = replay(seasons, cutoff, mode == "restart")
    active = abs(p[:, 1, 0] - p[:, 2, 0]) > 1e-12
    return mode, label, np.column_stack((meta[:, :2], active)), scores(p, meta[:, 2])


def report(mode, groups):
    labels = np.concatenate([np.repeat(k, len(m)) for k, m, _ in groups])
    n, jump, active = np.concatenate([m for _, m, _ in groups]).T
    values = np.concatenate([v for _, _, v in groups])
    masks = {"all": n >= 2, "triggered": active > 0}
    required = ["all"]
    if mode in HISTORIES:
        check_control(mode, labels, values, version="v10")
        for key in np.unique(labels):
            masks[key] = labels == key
    else:
        seeds = BANKS[mode] if mode in BANKS else [*BANKS["validation"], *BANKS["fresh"]]
        unique, counts = np.unique(labels, return_counts=True)
        if list(unique) != list(seeds) or not (counts == 336).all():
            raise ValueError(f"Changed simulation coverage for {mode}")
        masks.update(
            stable=labels % 2 == 0,
            shifted=jump > 0,
            first=jump == 1,
            later=jump > 1,
            shifted_triggered=(jump > 0) & (active > 0),
        )
        required.extend(("stable", "shifted"))
    passed = np.ones(2, dtype=bool)
    for name, mask in masks.items():
        v = values[mask]
        if not len(v):
            raise ValueError(f"Missing {name} for {mode}")
        means = v.mean(0)
        print(
            mode,
            name,
            len(v),
            *(f"{x:.9f}" for x in means.flat),
            "picks",
            *np.diff(v[:, :, 2].sum(0)),
            flush=True,
        )
        if name in required:
            passed &= (np.diff(means[:, :2], axis=0) < 0).all(1)
            for i in range(2):
                wins, interval = season_check(v[:, i : i + 2], labels[mask])
                print(mode, name, i + 1, "improved", *wins, "intervals", *interval.flat)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true", help="Verify both recorded decisions")
    args = parser.parse_args()
    jobs = [(mode, key) for mode in HISTORIES for key in SEASONS]
    jobs += [(mode, seed) for mode, seeds in BANKS.items() for seed in seeds]
    results = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, label, meta, values in pool.map(evaluate, jobs):
            results[mode].append((label, meta, values))
    results["pooled"] = results["validation"] + results["fresh"]
    print(
        "Mode, group, games, v10 / fixed / extra half Brier, log loss, correct, net picks per step"
    )
    passes = {k: report(k, groups) for k, groups in results.items()}
    passed = np.logical_and.reduce([passes[k] for k in (*HISTORIES, "pooled", "additional")])
    print("Fixed, extra if fixed passes", *passed)
    if args.check and not np.array_equal(passed, [True, False]):
        parser.exit(1, "Unexpected comparison results\n")


if __name__ == "__main__":
    main()
