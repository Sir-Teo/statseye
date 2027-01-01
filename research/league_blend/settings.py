"""Compare existing Blend settings on the same 22 soccer divisions."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import league_days
from statseye.gui.history import _outcome

from . import draws
from .records import season_check
from .report import scores
from .sports import VERSIONS

SETTINGS = (("other", False), ("soccer", False), ("soccer", True))


def compare(job):
    group, key, seasons, cutoff, restart = job
    predictions, outcomes = [], []
    for year, fixtures in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            models = [VERSIONS["v13"][1](sport=s, promotion=promotion) for s, promotion in SETTINGS]
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and models[0].prior >= 2 and models[0].prior > models[0].draws:
                for g in day.games:
                    forecasts = [model.components(g.contest) for model in models]
                    if forecasts[0][:2] != forecasts[1][:2] or forecasts[1][0] != forecasts[2][0]:
                        raise ValueError("Forecast inputs diverged")
                    predictions.append([x[2] for x in forecasts])
                    outcomes.append(_outcome(g.margin))
            for model in models:
                model.learn_day(day.games)
    p = np.asarray(predictions)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid predictions")
    if restart and not np.array_equal(p[:, 1], p[:, 2]):
        raise ValueError("Promotion changed a single-season forecast")
    y = np.array(outcomes)
    draw = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return (
        group,
        restart,
        key,
        np.dstack((scores(p, y), draw, p[:, :, 1], np.broadcast_to((y == 1)[:, None], draw.shape))),
    )


def report(group, restart, leagues, rows):
    if (len(leagues), sum(map(len, leagues.values()))) != draws.EXPECTED[group, restart]:
        raise ValueError("Unexpected coverage")
    if set(leagues).intersection(draws.PRIMARY) != (
        set(draws.PRIMARY) if group == "primary" else set()
    ):
        raise ValueError("Unexpected divisions")
    values = np.concatenate(list(leagues.values()))
    labels = np.concatenate([np.repeat(k, len(v)) for k, v in leagues.items()])
    history = "restart" if restart else "continuous"
    print(group, history, len(values), *values.mean(0).flat)
    if group == "primary":
        for col, source in [(0, "v13-generic"), (2, "v9")]:
            with Path(__file__).with_name(source + ".csv").open(newline="") as f:
                row = next(
                    r
                    for r in csv.DictReader(f)
                    if r["history"] == history and r["sport"] == "soccer"
                )
            if [f"{v:.7f}" for v in values[:, col, :3].mean(0)] != [
                row[k] for k in ("half_brier", "log_loss", "correct")
            ]:
                raise ValueError(f"Changed {source} control")
    differences(values, labels)
    for name, v in [("all", values), *sorted(leagues.items())]:
        for (sport, promotion), means in zip(SETTINGS, v.mean(0), strict=True):
            rows.append(
                [
                    group,
                    history,
                    name,
                    sport,
                    str(promotion),
                    str(len(v)),
                    *(f"{x:.9f}" for x in means),
                ]
            )


def differences(values, labels):
    for old, new in [(0, 1), (0, 2), (1, 2)]:
        wins, interval = season_check(values[:, [old, new], :3], labels)
        print(
            old,
            new,
            "improved",
            *wins,
            "picks",
            (values[:, new, 2] - values[:, old, 2]).sum(),
            "interval",
            *interval.flat,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = defaultdict(dict)
    rows = [
        [
            "group",
            "history",
            "division",
            "sport",
            "promotion",
            "games",
            "half_brier",
            "log_loss",
            "correct",
            "draw_brier",
            "forecast_draw_rate",
            "actual_draw_rate",
        ]
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        for group, restart, key, v in pool.map(compare, draws.jobs(False)):
            if key in results[group, restart]:
                raise ValueError("Duplicate division")
            results[group, restart][key] = v
    if results.keys() != draws.EXPECTED.keys():
        raise ValueError("Missing comparison")
    for (group, restart), leagues in results.items():
        report(group, restart, leagues, rows)
    for restart in (True, False):
        leagues = results["primary", restart] | results["transfer", restart]
        values = np.concatenate(list(leagues.values()))
        labels = np.concatenate([np.repeat(k, len(v)) for k, v in leagues.items()])
        print("All 22", "restart" if restart else "continuous", len(values), *values.mean(0).flat)
        differences(values, labels)
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Soccer setting scores changed\n")
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
