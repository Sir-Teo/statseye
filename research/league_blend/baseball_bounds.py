"""Check fixed baseball blends under both histories. See baseball_road.md and baseball_one_run.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import baseball_hosts, baseball_mixtures, baseball_one_run, baseball_road, baseball_streak

TRIALS = (*baseball_mixtures.TRIALS, baseball_road)
ADDITIONS = (baseball_hosts, baseball_one_run)


def evaluate(job):
    idx, restart, key = job
    return baseball_mixtures.evaluate((TRIALS + ADDITIONS)[idx], key, restart)


def rows(workers, *, additions=False):
    trials = ADDITIONS if additions else TRIALS
    yield [
        "trial",
        "history",
        "sample",
        "games",
        "probability_brier",
        "probability_log",
        "log_odds_log",
        "log_odds_brier_bound",
    ]
    jobs = [
        (i, restart, sample)
        for i, _ in enumerate(trials, start=len(TRIALS) if additions else 0)
        for restart in (True, False)
        for sample in ("recent", "transfer")
    ]
    with ProcessPoolExecutor(workers) as pool:
        results = iter(pool.map(evaluate, jobs))
        for script in trials:
            for history in ("restart", "continuous"):
                recent, mask = next(results)
                transfer, other = next(results)
                for label, part in [
                    ("recent-all", recent),
                    ("transfer-all", transfer),
                    ("pooled-swing", np.concatenate([recent[mask], transfer[other]])),
                ]:
                    yield [
                        Path(script.__file__).stem,
                        history,
                        label,
                        str(len(part)),
                        *(f"{v:.12f}" for v in part.mean(0)),
                    ]


def verify(rows, *, extended=False):
    """Check necessary components and a lower bound on the worst Brier change."""
    trials = TRIALS + ADDITIONS if extended else TRIALS
    data = {tuple(row[:3]): dict(zip(rows[0], row, strict=True)) for row in rows[1:]}
    expected = {
        (Path(script.__file__).stem, history, sample)
        for script in trials
        for history in ("restart", "continuous")
        for sample in ("recent-all", "transfer-all", "pooled-swing")
    }
    if data.keys() != expected or len(data) != len(rows) - 1:
        raise ValueError("Missing or repeated baseball sample")
    # Weighted sums of benchmark scores, never weights on forecasts. Each
    # calculation uses one shared vector of model weights across histories.
    bounds = {}
    for script in trials:
        name = Path(script.__file__).stem
        restart = data[name, "restart", "recent-all"]
        continuous = data[name, "continuous", "recent-all"]
        swings = data[name, "continuous", "pooled-swing"]
        earlier = data[name, "continuous", "transfer-all"]
        for brier, loss in [
            ("probability_brier", "probability_log"),
            ("log_odds_brier_bound", "log_odds_log"),
        ]:
            a, b, c = (float(row[brier]) for row in (restart, continuous, swings))
            # Include the earlier period in this inequality for the two new
            # trials. The original six also satisfy this stronger check.
            road_test = b + c / 8
            if extended:
                road_test += 0.12 * float(earlier[brier])
            if script is not baseball_road and not road_test > 1e-9:
                raise ValueError(f"Cannot exclude a blend without the road rule for {name}")
            if script is not baseball_streak and not b + float(swings[loss]) / 4 > 1e-9:
                raise ValueError(f"Cannot exclude a blend without the five-game rule for {name}")
            lower = (5 * a + 11 * b + 6 * c) / 22
            if not lower > -2.599e-6:
                raise ValueError(f"Cannot reproduce the worst-score bound for {name}")
            if extended and not lower > (31.4e-6 if script is baseball_one_run else -2.52e-6):
                raise ValueError(f"Cannot reproduce the one-run weight bound for {name}")
            bounds[name, brier] = lower
    return bounds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--additions", action="store_true", help="Replay the two trials after the road rule"
    )
    args = parser.parse_args()
    if args.check:
        actual = list(rows(args.workers, additions=args.additions))
        original = Path(__file__).with_suffix(".csv")
        snapshot = (
            original.with_name("baseball_bounds_additions.csv") if args.additions else original
        )
        with snapshot.open(newline="") as f:
            if actual != list(csv.reader(f)):
                raise ValueError("Changed baseball bounds")
        if args.additions:
            with original.open(newline="") as f:
                previous = list(csv.reader(f))
            verify(previous)
            if previous[0] != actual[0]:
                raise ValueError("Baseball bound columns differ")
            actual = previous + actual[1:]
        for (name, metric), value in verify(actual, extended=args.additions).items():
            print(name, metric, f"{value:.12f}")
    else:
        for row in rows(args.workers, additions=args.additions):
            print(",".join(row))


if __name__ == "__main__":
    main()
