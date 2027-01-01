"""Sensitivity to tennis result delays and the mix of weeks in the archive."""

import argparse
import csv
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from pathlib import Path

import numpy as np

from statseye.adaptive import league_days
from statseye.gui.history import _outcome

from .report import scores
from .sports import VERSIONS, inputs


def forecasts(seasons, cutoff, lag):
    """Reproduce the v6 opponent study."""
    for day, before, after, outcome, _ in paired_forecasts(seasons, cutoff, lag, version="v6"):
        yield day, before, after, outcome


def paired_forecasts(seasons, cutoff, lag, *, version):
    yield from model_forecasts(seasons, cutoff, lag, VERSIONS[version])


def forecast_dates(seasons, cutoff, lag, models):
    """Score all matches with one cutoff per UTC date, queuing unreleased results."""
    if lag < 1:
        raise ValueError("Withhold at least the current date")
    old, new = (cls(sport="tennis") for cls in models)
    pending = deque()
    days = defaultdict(list)
    for rows in seasons.values():
        for row in rows:
            days[row["date"]].append(row)
    for day in league_days(days):
        when = date.fromisoformat(day.date)
        while pending and (when - pending[0][0]).days >= lag:
            games = pending.popleft()[1]
            old.learn_day(games)
            new.learn_day(games)
        if old.prior >= 2 and old.prior > old.draws:
            scheduled = [g for g in day.games if int(g.contest.season) >= cutoff]
            if scheduled:
                yield when.toordinal(), old, new, scheduled
        pending.append((when, day.games))


def model_forecasts(seasons, cutoff, lag, models):
    for when, old, new, games in forecast_dates(seasons, cutoff, lag, models):
        for g in games:
            q, a, before = old.components(g.contest)
            quick, adaptive, after = new.components(g.contest)
            if q != quick or a != adaptive:
                raise ValueError("Input forecasts diverged")
            few = min(old._match(g.contest).seen)
            if before.draw != after.draw or (not few and before != after):
                raise ValueError("Draw or debut changed")
            yield when, before, after, _outcome(g.margin), few


def _evaluate(job, *, models):
    tour, first, last, lag = job
    _, seasons = inputs(tour, first, last)
    days, before, after, y, _ = zip(*model_forecasts(seasons, last, lag, models), strict=True)
    p = np.stack((before, after), axis=1)
    if not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid tennis probabilities")
    return np.array(days), p, np.array(y)


def check_control(restart, values, version="v9"):
    mode = "restart" if restart else "continuous"
    with Path(__file__).with_name(f"{version}.csv").open(newline="") as f:
        row = next(r for r in csv.DictReader(f) if r["history"] == mode and r["sport"] == "tennis")
    expected = [row[k] for k in ("half_brier", "log_loss", "correct")]
    if len(values) != int(row["games"]) or [f"{x:.7f}" for x in values[:, 0].mean(0)] != expected:
        raise ValueError("Unexpected tennis control")


def samples(models, *, development, workers):
    evaluate = partial(_evaluate, models=models)
    yield from grouped_samples(evaluate, development=development, workers=workers)


def grouped_samples(evaluate, *, development, workers):
    """Yield both tours separately and pooled on the registered dates and delays."""
    sizes = (
        {(2025, 2025, 1): 5865}
        if development
        else {
            (2026, 2026, 1): 5510,
            (2025, 2026, 1): 5515,
            (2026, 2026, 3): 5484,
            (2025, 2026, 3): 5515,
        }
    )
    jobs = [(tour, *sample) for sample in sizes for tour in ("atp", "wta")]
    groups = defaultdict(list)
    with ProcessPoolExecutor(workers) as pool:
        for (tour, *sample), values in zip(jobs, pool.map(evaluate, jobs), strict=True):
            groups[tuple(sample)].append((tour, values))
    for sample, group in groups.items():
        first, last, lag = sample
        suffix = " development" if development else " delayed" if lag == 3 else ""
        pooled = tuple(np.concatenate(v) for v in zip(*(v for _, v in group), strict=True))
        if len(pooled[0]) != sizes[sample]:
            raise ValueError("Unexpected comparison size")
        yield first, last, lag, suffix, group, pooled


def compare(job):
    tour, restart, lag = job
    _, seasons = inputs(tour, 2026 if restart else 2025, 2026)
    days, before, after, results = zip(*forecasts(seasons, 2026, lag), strict=True)
    values = scores(np.stack((before, after), axis=1), np.array(results))
    return restart, lag, np.array(days), values


def report(days, values):
    # Monday through Sunday, with both tours and both methods always together.
    weeks, index, counts = np.unique((days - 1) // 7, return_inverse=True, return_counts=True)
    totals = np.zeros((len(weeks), 3))
    np.add.at(totals, index, values[:, 1] - values[:, 0])
    n = len(weeks)
    draws = np.random.default_rng(612).multinomial(n, np.full(n, 1 / n), size=20000)
    delta = draws @ totals / (draws @ counts)[:, None]
    print(len(days), "games in", n, "weeks. Half Brier, log loss, correct")
    print(values.mean(0), "pick change", totals[:, 2].sum())
    print("Paired 95% intervals", np.quantile(delta, [0.025, 0.975], axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    jobs = [
        (tour, restart, lag)
        for restart in (True, False)
        for lag in (1, 3)
        for tour in ("atp", "wta")
    ]
    groups = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for restart, lag, days, values in pool.map(compare, jobs):
            groups[restart, lag].append((days, values))
    for (restart, lag), samples in groups.items():
        print("restart" if restart else "continuous", "minimum calendar gap", lag)
        dates, games = zip(*samples, strict=True)
        report(np.concatenate(dates), np.concatenate(games))


if __name__ == "__main__":
    main()
