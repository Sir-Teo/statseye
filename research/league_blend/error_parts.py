"""Where does Blend gain or lose half Brier? See error_parts.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import league_days
from statseye.gui.history import _outcome

from .paired import Comparison
from .report import brier_parts, clusters, scores
from .sports import SEASONS, VERSIONS, inputs


def measures(p, y):
    if not len(p) or (p < 0).any() or not np.isfinite(p).all() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid forecast")
    values = scores(p, y)
    parts = brier_parts(p, y)
    if not np.allclose(parts.sum(2), values[:, :, 0], rtol=0, atol=1e-12):
        raise ValueError("Brier components do not sum to the game scores")
    missed = (p[:, :, 1] == 0) & (y[:, None] == 1)
    return np.dstack((values, parts, missed))


def observations(sport, seasons, cutoff, restart):
    """Yield paired forecasts with the number of games already played this season."""
    for year, fixtures in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model = VERSIONS["v19"][1](sport=sport, promotion=sport in ("soccer", "handball"))
        start = model.prior
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and model.prior >= 2 and model.prior > model.draws:
                for g in day.games:
                    yield year, model.prior - start, model.components(g.contest), _outcome(g.margin)
            model.learn_day(day.games)


def replay(sport, seasons, cutoff, restart):
    _, _, predictions, outcomes = zip(*observations(sport, seasons, cutoff, restart), strict=True)
    return measures(np.asarray(predictions), np.asarray(outcomes))


def evaluate(job):
    key, restart = job
    first, cutoff, last = SEASONS[key]
    sport, seasons = inputs(key, cutoff if restart else first, last)
    return sport, replay(sport, seasons, cutoff, restart)


def summarize(groups):
    results = Comparison()
    results.rows[0] = [
        "history",
        "sport",
        "model",
        "games",
        "half_brier",
        "log_loss",
        "correct",
        "draw_part",
        "win_gap_part",
        "zero_on_draw",
    ]
    with Path(__file__).with_name("v19.csv").open(newline="") as f:
        expected = {(r[0], r[1]): r[2:] for r in list(csv.reader(f))[1:]}
    for restart in (True, False):
        label = "restart" if restart else "continuous"
        sports = {k: np.concatenate(list(v.values())) for k, v in groups[restart].items()}
        pooled = np.concatenate(list(sports.values()))
        labels = np.concatenate(
            [
                np.repeat(key, len(values))
                for competitions in groups[restart].values()
                for key, values in competitions.items()
            ]
        )
        for sport, values in [*sports.items(), ("pooled", pooled)]:
            means = values.mean(0)
            if sport != "pooled" and [
                str(len(values)),
                *(f"{x:.7f}" for x in means[2, :3]),
            ] != expected.pop((label, sport)):
                raise ValueError(f"v19 control changed for {label} {sport}")
            for i, name in enumerate(["Quick", "Adaptive", "Blend"]):
                results.rows.append(
                    [
                        label,
                        sport,
                        name,
                        str(len(values)),
                        *(f"{x:.10f}" for x in means[i, :5]),
                        str(int(values[:, i, 5].sum())),
                    ]
                )
        for row in clusters(pooled[:, :, :3], labels):
            print(
                label,
                row["control"],
                row["measure"],
                row["average_delta"],
                row["low95"],
                row["high95"],
            )
    if expected:
        raise ValueError("Incomplete evaluation")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    groups = defaultdict(lambda: defaultdict(dict))
    jobs = [(key, r) for r in (True, False) for key in SEASONS]
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, restart), (sport, values) in zip(jobs, pool.map(evaluate, jobs), strict=True):
            groups[restart][sport][key] = values
    results = summarize(groups)
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
