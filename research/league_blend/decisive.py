"""Replay one confidence adjustment for Other with v13 draws held fixed."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from statseye import any_sport
from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _clip, _logit, _win

from .gap import ARCHIVE
from .records import season_check
from .replay import jobs as archive_jobs
from .report import EXPECTED, scores
from .sports import SEASONS, VERSIONS, inputs
from .unknown import HISTORIES, SEEDS, check_control

EVALUATION = {str(k): range(k, k + 384) for k in (4800, 6000, 7200, 8400, 9600, 11000)}
BANKS = {
    **SEEDS,
    "extra_dev": range(10400, 10592),
    **EVALUATION,
}
POOLED = (*SEEDS["validation"], *SEEDS["fresh"])
REQUIRED = {*HISTORIES, "full", "pooled", *EVALUATION}


def candidates(model, game):
    q, a, base = model.components(game)
    m = model._match(game)
    if not min(m.seen):
        return (base,) * 4
    mix = model._mix
    w = mix._weight(m)
    weight = w + (1 - w) * min(1, abs(mix._trend(m)))
    target = (1 - weight) * _logit(_win(q)) + weight * _logit(_win(a))
    mass = (1 - 0.5 ** ((m.prior - m.draws) / 2000)) / (1 - 0.5 ** (1 / 2000))
    strength = (mix.calibration.ss + mix.calibration.slope + 4) / (mass + 60)
    share = min(1, max(0, (strength - 0.03) / 0.09))
    z = log(base.home / base.away)
    b = 2 * _win(base) - 1
    pull = 0.20 * abs(b) * (target - z)
    early = 0.10 * b * (share - 0.25) * 200 / (200 + m.prior)

    def adjust(delta):
        if not delta:
            return base
        win = 1 / (1 + exp(-z - _clip(delta, 0.25)))
        return Chances((1 - base.draw) * win, base.draw, (1 - base.draw) * (1 - win))

    return base, adjust(pull + early), adjust(pull), adjust(early)


def replay(seasons, cutoff, restart, *, minimum=2, recent=(), opening=False):
    rows, predictions = [], []
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model = VERSIONS["v13"][1](sport="other")
        days = defaultdict(list)
        for row in games:
            days[row["date"]].append(row)
        for day in league_days(days):
            if opening and model.prior >= 100:
                break
            if year >= cutoff and model.prior >= minimum and model.prior > model.draws:
                for g in day.games:
                    c = g.contest
                    p = candidates(model, c)
                    m = model._match(c)
                    if not min(m.seen) and any(x != p[0] for x in p[1:]):
                        raise ValueError("Changed debut")
                    shifted = any((day.date, t) in recent for t in any_sport.names(c))
                    rows.append((m.prior, shifted, model._mix._trend(m) != 0, _outcome(g.margin)))
                    predictions.append(p)
            model.learn_day(day.games)
    p = np.asarray(predictions)
    if (
        not len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
        or (p[:, :, 1] != p[:, :1, 1]).any()
    ):
        raise ValueError("Invalid probabilities or changed draw")
    return np.asarray(rows), p


def evaluate(job):
    mode, key = job
    if mode in HISTORIES:
        first, cut, end = SEASONS[key]
        label, seasons = inputs(key, cut if mode == "restart" else first, end)
        meta, p = replay(seasons, cut, mode == "restart")
    elif mode in ARCHIVE:
        name, _, years = key
        label = "nba" if name == "nba_recent" else name
        _, seasons = inputs(name, years[0], years[-1])
        if list(seasons) != list(years) or not all(seasons.values()):
            raise ValueError("Unexpected archive seasons")
        opening = mode == "opening"
        meta, p = replay(seasons, years[0], False, minimum=2 if opening else 20, opening=opening)
    else:
        label = key
        games, recent = league(key)
        meta, p = replay({0: games}, 0, False, minimum=20, recent=recent)
    return mode, label, diagnostics(meta, p), scores(p, meta[:, -1])


def diagnostics(meta, p):
    """With fixed draws, half Brier changes by movement squared plus a linear term."""
    picks = p[:, :2] == p[:, :2].max(2, keepdims=True)
    changed = np.any(picks[:, 0] != picks[:, 1], axis=1)
    y = meta[:, -1]
    step = p[:, 1, 0] - p[:, 0, 0]
    residual = p[:, 0, 0] - p[:, 0, 2] - (y == 0) + (y == 2)
    return np.column_stack((meta, changed, step**2, step * residual))


def passes(delta, historical):
    half, loss, picks = delta
    return half < 0 and loss < 0 and (not historical or picks >= 0)


def report(mode, groups, rows):
    labels = np.concatenate([np.repeat(k, len(m)) for k, m, _ in groups])
    meta = np.concatenate([m for _, m, _ in groups])
    v = np.concatenate([s for _, _, s in groups])
    n, jump, trend, _, changed, cost, direction = meta.T
    if not np.allclose(v[:, 1, 0] - v[:, 0, 0], cost + direction, rtol=0, atol=1e-12):
        raise ValueError("Half Brier breakdown differs from scored probabilities")
    masks = {"all": n >= 2, "trend": trend > 0}
    required = {"all"}
    historical = mode in HISTORIES or mode in ARCHIVE
    if mode in HISTORIES:
        check_control(mode, labels, v, version="v13")
        for sport in np.unique(labels):
            masks[sport] = labels == sport
    elif mode in ARCHIVE:
        if len(np.unique(labels)) != 13 or len(meta) != ARCHIVE[mode]:
            raise ValueError("Unexpected archive sample")
        if mode == "opening" and (n < 20).sum() != EXPECTED["2-19"]:
            raise ValueError("Unexpected opening count")
    else:
        unique, counts = np.unique(labels, return_counts=True)
        bank = POOLED if mode == "pooled" else BANKS[mode]
        if list(unique) != list(bank) or not (counts == 336).all():
            raise ValueError("Unexpected simulated leagues")
        masks.update(
            stable=labels % 2 == 0,
            shifted=jump > 0,
            shift_trend=(jump > 0) & (trend > 0),
            stable_trend=(labels % 2 == 0) & (trend > 0),
        )
        required.update(("stable", "shifted"))
    for key, mask in [("2-19", n < 20), ("20-99", (n >= 20) & (n < 100)), ("100+", n >= 100)]:
        if mask.any():
            masks[key] = mask
    ok = True
    for name, mask in masks.items():
        games = v[mask]
        if not len(games):
            raise ValueError("Missing sample")
        delta = (games[:, 1] - games[:, 0]).sum(0)
        row = [
            mode,
            name,
            str(len(games)),
            *(f"{x:.9f}" for x in games.mean(0).flat),
            f"{delta[2]:g}",
            str(int(changed[mask].sum())),
        ]
        rows.append(row)
        print(
            *row,
            "movement",
            f"{cost[mask].mean():.9f}",
            "direction",
            f"{direction[mask].mean():.9f}",
            flush=True,
        )
        if name in required:
            wins, interval = season_check(games[:, :2], labels[mask])
            print(mode, name, "improved", *wins, "interval", *interval.flat)
            ok &= passes(delta, historical)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--check", action="store_true", help="Reproduce the reported summary and decision"
    )
    args = parser.parse_args()
    rows = [
        [
            "sample",
            "group",
            "games",
            *(
                f"{model}_{metric}"
                for model in ("v13", "trial", "pull", "early")
                for metric in ("half_brier", "log_loss", "correct")
            ),
            "net_picks",
            "changed_picks",
        ]
    ]
    tasks = {**dict.fromkeys(HISTORIES, SEASONS), **BANKS}
    tasks.update({mode: archive_jobs("continuous" if mode == "full" else mode) for mode in ARCHIVE})
    results = defaultdict(list)
    passed = {}
    jobs = [(mode, key) for mode, group in tasks.items() for key in group]
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, key, meta, v in pool.map(evaluate, jobs):
            results[mode].append((key, meta, v))
            if len(results[mode]) == len(tasks[mode]):
                passed[mode] = report(mode, results[mode], rows)
    passed["pooled"] = report("pooled", results["validation"] + results["fresh"], rows)
    if passed.keys() != tasks.keys() | {"pooled"}:
        raise ValueError("Missing sample")
    failed = sorted(k for k in REQUIRED if not passed[k])
    print("Failed comparisons", failed)
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)) or not failed:
                parser.exit(1, "Changed decisive odds comparison or decision\n")


if __name__ == "__main__":
    main()
