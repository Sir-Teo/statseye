"""Fixed trials for basketball records and baseball rest. See records.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .replay import OpponentBlend
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models


class BaseballTrial(OpponentBlend):
    """Rejected rest rule, kept only to reproduce the comparison."""

    def __init__(self, **options):
        super().__init__(**options)
        self._mix.profile = self._mix.profile._replace(rest=0.04)


TRANSFER = {"nba": (1990, 2005, 2015), "wnba": (2012, 2012, 2026), "mlb": (2004, 2014, 2019)}
PRIMARY = {k: SEASONS[k] for k in ("nba_recent", "mlb")}


def evaluate(job):
    league, (first, cutoff, last), restart = job
    sport, seasons = inputs(league, cutoff if restart else first, last)
    models = (OpponentBlend, BaseballTrial) if league == "mlb" else VERSIONS["v7"]
    p, y, years = paired_models(sport, seasons, cutoff, restart, *models)
    return scores(p, y), years


def season_check(values, years):
    """Keep both forecasts and every game in the same season together."""
    delta = values[:, 1] - values[:, 0]
    labels, index, counts = np.unique(years, return_inverse=True, return_counts=True)
    n = len(labels)
    totals = np.zeros((n, 3))
    np.add.at(totals, index, delta)
    draws = np.random.default_rng(405).multinomial(n, np.full(n, 1 / n), size=20000)
    changes = (draws @ totals) / (draws @ counts)[:, None]
    return (totals[:, :2] < 0).sum(0), np.quantile(changes, [0.025, 0.975], axis=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    jobs = [
        (k, v, r)
        for sample in (TRANSFER, PRIMARY)
        for k, v in sample.items()
        for r in (False, True)
    ]
    groups = defaultdict(list)

    def report(label, values):
        print(
            label,
            len(values),
            *(f"{v:.9f}" for v in values.mean(0).flat),
            "picks",
            np.diff(values.sum(0), axis=0)[0, 2],
            flush=True,
        )

    with ProcessPoolExecutor(args.workers) as pool:
        for (key, years, restart), (values, labels) in zip(
            jobs, pool.map(evaluate, jobs), strict=True
        ):
            report((key, years, restart), values)
            wins, bounds = season_check(values, labels)
            print(
                "Seasons with lower losses",
                wins,
                "of",
                len(np.unique(labels)),
                "paired 95% intervals",
                bounds,
            )
            if key in ("nba", "wnba"):
                groups[restart].append(values)
    for r, values in groups.items():
        report(("transfer basketball", r), np.concatenate(values))


if __name__ == "__main__":
    main()
