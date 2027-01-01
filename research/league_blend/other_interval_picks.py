"""Check changes of favorite in the two failed Other comparisons."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league

from .other_interval import BANKS, Trial
from .other_schedule import predict
from .paired import changed_picks
from .report import scores
from .sports import SEASONS, inputs
from .stability import replay


def games(key):
    if isinstance(key, int):
        seasons, cutoff, restart = {0: league(key)[0]}, 0, False
    else:
        _, cutoff, end = SEASONS[key]
        _, seasons = inputs(key, cutoff, end)
        restart = True
    meta, pair = replay(
        seasons, cutoff, restart, minimum=2 if restart else 20, factory=Trial, predict=predict
    )
    return pair, meta[:, 1]


def summarize(pair, y):
    values = scores(pair, y)
    changed = changed_picks(pair)
    delta = values[:, 1, :2] - values[:, 0, :2]
    return [
        str(len(pair)),
        *(f"{x:.9f}" for x in values.mean(0).flat),
        f"{(values[:, 1, 2] - values[:, 0, 2]).sum():g}",
        str(changed.sum()),
        *(f"{x:g}" for x in values[changed, :, 2].sum(0)),
        str((y[changed] == 1).sum()),
        *(str(n) for n in (pair[changed, :, 1] == pair[changed].max(axis=2)).sum(axis=0)),
        *(f"{x:.9f}" for m in (changed, ~changed) for x in delta[m].sum(0) / len(pair)),
    ]


def report(workers):
    with Path(__file__).with_name("other_interval.csv").open() as f:
        header, *data = csv.reader(f)
    records = {(row[0], row[1]): row for row in data}
    rows = [
        [
            *header,
            "changed_picks",
            "old_correct_changed",
            "new_correct_changed",
            "draws_changed",
            "old_draw_favorites",
            "new_draw_favorites",
            "changed_brier",
            "changed_log",
            "same_brier",
            "same_log",
        ]
    ]
    keys = [*SEASONS, *(i for i in BANKS["pooled"] if i % 2 == 0)]
    with ProcessPoolExecutor(workers) as pool:
        results = dict(zip(keys, pool.map(games, keys), strict=True))
    groups = {("restart", "all"): SEASONS, ("restart", "australian-football"): ["afl"]}
    for mode in ("validation", "fresh", "pooled"):
        groups[mode, "stable"] = [i for i in BANKS[mode] if i % 2 == 0]
    for key, members in groups.items():
        pair, y = (np.concatenate(t) for t in zip(*(results[m] for m in members), strict=True))
        row = [*key, *summarize(pair, y)]
        if row[: len(header)] != records[key]:
            raise ValueError(f"Changed scores for {key}")
        rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = report(args.workers)
    if args.check:
        with Path(__file__).with_suffix(".csv").open() as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Changed winner comparison\n")
    else:
        for row in rows:
            print(",".join(row))
