"""Replay draw width and recent margin surprises on the same v12 histories."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import erf, sqrt

import numpy as np

from research.adaptive.simulation import league
from statseye import any_sport
from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _clip

from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs
from .unknown import HISTORIES, SPACING_SEEDS, check_control

BANKS = {**SPACING_SEEDS, "new": range(8400, 8784)}
POOLED = (*BANKS["validation"], *BANKS["fresh"])


def candidates(model, game):
    base = model.forecast(game)
    m = model._match(game)
    if not m.draws:
        return base, base, base, base
    mix = model._mix
    _, _, win = mix._project(m)
    factor = (1 - 0.65 * (2 * win - 1) ** 2) * (mix.games + 32) / (mix.balance + 32)
    estimate = min(0.99, erf(m.step / (2 * sqrt(2) * m.scale)) * factor)
    share = min(1, 10 * m.draws / m.prior)
    width = share * 8 / (32 + m.draws) * _clip(estimate - base.draw, 0.20)
    trend = -share * 0.05 * base.draw * min(1, abs(mix._trend(m)))

    return adjusted(base, width, trend)


def adjusted(base, first, second):
    """Compare two draw adjustments jointly and separately at fixed winner odds."""

    def adjust(delta):
        if delta == 0:
            return base
        draw = base.draw + delta
        ratio = (1 - draw) / (1 - base.draw)
        return Chances(base.home * ratio, draw, base.away * ratio)

    return base, adjust(first + second), adjust(first), adjust(second)


def verified(model, current, game):
    forecasts = candidates(model, game)
    quick, adaptive, implemented = current.components(game)
    match = model._match(game)
    if (quick, adaptive) != (match.quick, match.adaptive):
        raise ValueError("Input forecasts changed")
    if max(abs(x - y) for x, y in zip(implemented, forecasts[1], strict=True)) > 1e-12:
        raise ValueError("Implementation differs from draw trial")
    return forecasts[0], implemented, *forecasts[2:]


def replay(seasons, cutoff, restart, *, minimum=2, recent=(), trial=None, opening=False):
    """Use one fit for a forecast-only trial, two to verify the shipped implementation."""
    rows, predictions = [], []
    rounds = {day: i for i, day in enumerate(sorted({day for day, _ in recent}), 1)}
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            if trial is None:
                model, current = (cls(sport="other") for cls in VERSIONS["v13"])
            else:
                model, current = VERSIONS["v13"][1](sport="other"), None
        days = defaultdict(list)
        for row in games:
            days[row["date"]].append(row)
        for day in league_days(days):
            if opening and model.prior >= 100:
                break
            if year >= cutoff and model.prior >= minimum and model.prior > model.draws:
                for g in day.games:
                    forecasts = (
                        verified(model, current, g.contest)
                        if trial is None
                        else trial(model, g.contest)
                    )
                    if not model.draws and any(p != forecasts[0] for p in forecasts[1:]):
                        raise ValueError("Changed a forecast before the first draw")
                    predictions.append(forecasts)
                    names = any_sport.names(g.contest)
                    shifted = any((day.date, name) in recent for name in names)
                    rows.append(
                        (
                            model.prior,
                            rounds[day.date] if shifted else 0,
                            forecasts[0].draw != forecasts[3].draw,
                            _outcome(g.margin),
                        )
                    )
            model.learn_day(day.games)
            if current is not None:
                current.learn_day(day.games)
    p = np.asarray(predictions)
    if (
        not len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Bad probabilities")
    relative = p[:, :, 0] / (p[:, :, 0] + p[:, :, 2])
    if (abs(relative - relative[:, :1]) > 1e-12).any():
        raise ValueError("Changed conditional odds")
    return np.asarray(rows), p


def evaluate(job, *, trial=None):
    mode, key = job
    if mode in HISTORIES:
        first, cutoff, end = SEASONS[key]
        label, seasons = inputs(key, cutoff if mode == "restart" else first, end)
        meta, p = replay(seasons, cutoff, mode == "restart", trial=trial)
    else:
        label = key
        games, recent = league(key)
        meta, p = replay({0: games}, 0, False, minimum=20, recent=recent, trial=trial)
    return scored(mode, label, meta, p)


def scored(mode, label, meta, p):
    y = meta[:, -1]
    draw = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return mode, label, meta, np.dstack((scores(p, y), draw)), p[:, :2, 1]


def passes(delta, history):
    half, loss, picks, draw = delta
    return half < 0 and loss < 0 and (not history or (picks >= 0 and draw < 0))


def report(mode, groups, *, banks=BANKS, control="v12", parts="width and trend"):
    labels = np.concatenate([np.repeat(key, len(m)) for key, m, _, _ in groups])
    meta, values, draw = (
        np.concatenate(columns) for columns in zip(*(g[1:] for g in groups), strict=True)
    )
    n, jump, trend, y = meta.T
    historical = mode in HISTORIES
    masks = {"all": n >= 2, "trend": trend > 0}
    required = {"all"}
    if historical:
        check_control(mode, labels, values[:, :, :3], version=control)
        for sport in np.unique(labels):
            masks[sport] = labels == sport
    else:
        unique, counts = np.unique(labels, return_counts=True)
        seeds = POOLED if mode == "pooled" else banks[mode]
        if list(unique) != list(seeds) or not (counts == 336).all():
            raise ValueError("Simulation coverage changed")
        masks.update(
            stable=labels % 2 == 0,
            shifted=jump > 0,
            first=jump == 1,
            later=jump > 1,
            shift_trend=(jump > 0) & (trend > 0),
        )
        if mode == "unseen":
            masks.update(
                stable_trend=(labels % 2 == 0) & (trend > 0),
                shift_quiet=(jump > 0) & (trend == 0),
                other_trend=(jump == 0) & (trend > 0),
            )
        if mode not in ("development", "validation", "fresh"):
            required.update(("stable", "shifted"))
    ok = True
    for name, mask in masks.items():
        v = values[mask]
        if not len(v):
            raise ValueError(f"No games for {mode} {name}")
        delta = (v[:, 1] - v[:, 0]).sum(0)
        print(
            mode,
            name,
            len(v),
            *(f"{x:.9f}" for x in v.mean(0)[:2].flat),
            "picks",
            delta[2],
            "draws",
            int((y[mask] == 1).sum()),
            *draw[mask].mean(0),
            flush=True,
        )
        if name in required:
            wins, interval = season_check(v[:, :2, :3], labels[mask])
            print(mode, name, "improved", *wins, "interval", *interval.flat)
            print(mode, name, f"{parts} alone", *(f"{x:.9f}" for x in v.mean(0)[2:].flat))
            ok &= passes(delta, historical)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true", help="Require all evaluation criteria")
    args = parser.parse_args()
    jobs = [(mode, key) for mode in HISTORIES for key in SEASONS]
    jobs.extend((mode, key) for mode, seeds in BANKS.items() for key in seeds)
    results = defaultdict(list)
    passed = {}
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, key, meta, values, draw in pool.map(evaluate, jobs):
            results[mode].append((key, meta, values, draw))
            if len(results[mode]) == len(SEASONS if mode in HISTORIES else BANKS[mode]):
                passed[mode] = report(mode, results[mode])
    passed["pooled"] = report("pooled", results["validation"] + results["fresh"])
    required = {*HISTORIES, *BANKS, "pooled"} - {"development"}
    if not required <= passed.keys():
        raise ValueError("Missing evaluation sample")
    failed = sorted(k for k in required if not passed[k])
    if failed and args.check:
        parser.exit(1, f"Failed comparisons: {failed}\n")
    print("Failed comparisons", failed)


if __name__ == "__main__":
    main()
