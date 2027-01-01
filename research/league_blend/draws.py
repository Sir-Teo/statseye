"""Paired test of soccer draw probabilities on the existing local archives."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from research.entrants.sources import soccer

from .report import scores
from .sports import SEASONS, inputs, paired

PRIMARY = ("en.1", "de.1")
# Paired sample sizes in draws.md. Restarts skip the initial training dates.
EXPECTED = {
    ("primary", True): (2, 4034),
    ("primary", False): (2, 4116),
    ("transfer", True): (20, 36929),
    ("transfer", False): (20, 37413),
}


def compare(job):
    group, league, seasons, cutoff, restart = job
    p, y = paired("soccer", seasons, cutoff, restart, version="v5")
    draw_error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    metrics = np.dstack((scores(p, y), draw_error))
    return group, restart, league, metrics


def jobs(development):
    for key in PRIMARY:
        first, cutoff, last = SEASONS[key]
        if development:
            cutoff, last = first, cutoff - 1
        _, seasons = inputs(key, first, last)
        for restart in (True, False):
            yield "development" if development else "primary", key, seasons, cutoff, restart
    if development:
        return
    for history in soccer(Path(".data")):
        if history.league in PRIMARY:
            continue
        seasons = defaultdict(list)
        for row in history.rows:
            seasons[int(row["season"])].append(row)
        for restart in (True, False):
            yield "transfer", history.league, seasons, min(seasons), restart


def report(leagues):
    values = np.concatenate(list(leagues.values()))
    print("Half Brier, log loss, correct, draw Brier")
    print(len(values), values.mean(0), "change", np.diff(values.mean(0), axis=0))
    totals = np.array([(v[:, 1] - v[:, 0]).sum(0) for v in leagues.values()])
    print("Change in picks", totals[:, 2].sum())
    print("Lower half Brier", int((totals[:, 0] < 0).sum()), "of", len(leagues))
    for name, diff in zip(leagues, totals, strict=True):
        print(name, len(leagues[name]), diff / len(leagues[name]))
    if len(leagues) >= 3:
        n = len(leagues)
        draws = np.random.default_rng(501).multinomial(n, np.full(n, 1 / n), size=20000)
        counts = np.array([len(v) for v in leagues.values()])
        print(
            "95% intervals",
            np.quantile(draws @ totals / (draws @ counts)[:, None], [0.025, 0.975], axis=0),
        )


def check(results):
    """All three losses must fall in every sample. Report picks separately."""
    if results.keys() != EXPECTED.keys():
        raise ValueError("Expected both primary and transfer samples in both histories")
    for (group, restart), leagues in results.items():
        label = f"{group} {'restart' if restart else 'continuous'}"
        if (len(leagues), sum(map(len, leagues.values()))) != EXPECTED[group, restart]:
            raise ValueError(f"Unexpected coverage in {label}")
        if set(leagues).intersection(PRIMARY) != (set(PRIMARY) if group == "primary" else set()):
            raise ValueError(f"Incorrect division split in {label}")
        old, new = np.concatenate(list(leagues.values())).mean(0)
        for index, name in [(0, "half Brier"), (1, "log loss"), (3, "draw Brier")]:
            if not new[index] < old[index]:
                raise ValueError(f"{name} did not improve in {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true", help="Require all four comparisons to pass")
    args = parser.parse_args()
    if args.development and args.check:
        parser.error("Use --check on the evaluation seasons only")
    results = defaultdict(dict)
    with ProcessPoolExecutor(args.workers) as pool:
        for group, restart, league, metrics in pool.map(compare, jobs(args.development)):
            if league in results[group, restart]:
                raise ValueError(f"Repeated division {league}")
            results[group, restart][league] = metrics
    for (group, restart), leagues in results.items():
        print(group, "restart" if restart else "continuous")
        report(leagues)
    if args.check:
        check(results)
        print("All three losses fell in all four comparisons.")


if __name__ == "__main__":
    main()
