"""Separate the previous basketball change from the visitor trial on the same dates."""

import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye import any_sport

from .basketball_yesterday import Baseline, Trial
from .form import SPLIT
from .paired import adjustment_slopes
from .report import scores
from .sports import VERSIONS, inputs, paired_models


def group(model, game):
    h, a = (model._adaptive.days_since(t, game) for t in any_sport.names(game))
    if game.neutral or (a != 1 and h != 1):
        return "other"
    if h == a:
        return "both"
    if a != 1:
        return "host"
    shift = model.shift(game)
    if not shift:
        return "visitor_skipped"
    return "visitor_home" if shift > 0 else "visitor_away"


def evaluate(job):
    key, restart = job
    first, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else first, end)
    records = []

    class Recorded(Trial):
        def components(self, game):
            records.append((group(self, game), Baseline.components(self, game)[2]))
            return super().components(game)

    pair, y, _ = paired_models(
        sport, seasons, cutoff, restart, VERSIONS["v29"][1], Recorded, check_inputs=True
    )
    groups, base = zip(*records, strict=True)
    p = np.stack((pair[:, 0], base, pair[:, 1]), axis=1)
    values = scores(p, y)
    history = "restart" if restart else "continuous"
    for name, indices in (("basketball_gaps", [0, 1]), ("basketball_yesterday", [1, 2])):
        with Path(__file__).with_name(name + ".csv").open(newline="") as f:
            (row,) = (r for r in csv.reader(f) if r[:2] == [key, history])
        if int(row[2]) != len(y) or row[3:9] != [f"{x:.9f}" for x in values.mean(0)[indices].flat]:
            raise ValueError("Grouped scores differ from " + name)
    return np.array(groups), p, y, values


def main():
    jobs = [(key, r) for key in SPLIT for r in (True, False)]
    with ProcessPoolExecutor(4) as pool:
        results = dict(zip(jobs, pool.map(evaluate, jobs), strict=True))
    for sample, keys in (("recent", ["nba_recent"]), ("transfer", ["nba", "wnba"]), ("all", SPLIT)):
        for r in (True, False):
            g, p, y, v = map(np.concatenate, zip(*(results[k, r] for k in keys), strict=True))
            print(
                sample,
                "restart" if r else "continuous",
                "slopes",
                adjustment_slopes(p[:, 1:], y).mean(0),
            )
            for name in ["back_to_back", *np.unique(g)]:
                keep = g != "other" if name == "back_to_back" else g == name
                print(
                    name,
                    keep.sum(),
                    "host actual",
                    (y[keep] == 0).mean(),
                    "forecasts",
                    p[keep, :, 0].mean(0),
                    "half Brier",
                    v[keep, :, 0].mean(0),
                    "log loss",
                    v[keep, :, 1].mean(0),
                    "correct",
                    v[keep, :, 2].sum(0),
                )


if __name__ == "__main__":
    main()
