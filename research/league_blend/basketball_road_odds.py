"""Audit visitor wins and the direction of log loss in the basketball road trial."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import basketball_road
from .form import SPLIT
from .report import scores
from .sports import inputs, paired_models


def replay(job):
    key, restart = job
    start, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else start, end)
    p, y, _ = paired_models(
        sport,
        seasons,
        cutoff,
        restart,
        basketball_road.Baseline,
        basketball_road.Trial,
        check_inputs=True,
    )
    return p, y


def audit(p, y):
    changed = np.any(p[:, 0] != p[:, 1], axis=1)
    # Even reversing the bonus cannot lower a probability by a factor
    # greater than exp(0.15) relative to the baseline.
    if np.any(p[:, :, 1]) or p[:, 0, (0, 2)].min() <= 1e-9 * np.exp(0.15) or (y == 1).any():
        raise ValueError("Expected two possible winners and unclipped log loss")
    shift = np.diff(np.log(p[changed, :, 2] / p[changed, :, 0]), axis=1)
    if not changed.any() or np.max(abs(shift - 0.15)) > 1e-12:
        raise ValueError("Unexpected visitor odds adjustment")
    expected = p[changed, :, 2].sum(axis=0)
    wins = int((y[changed] == 2).sum())
    return int(changed.sum()), wins, *expected, (expected[0] - wins) / len(y)


def run(workers):
    with Path(basketball_road.__file__).with_suffix(".csv").open(newline="") as f:
        saved = [row for row in csv.DictReader(f) if not row["sample"].endswith("-swing")]
    jobs = [(key, restart) for key in SPLIT for restart in (True, False)]
    with ProcessPoolExecutor(workers) as pool:
        blocks = dict(zip(jobs, pool.map(replay, jobs), strict=True))
    for restart in (True, False):
        blocks["transfer", restart] = tuple(
            np.concatenate(values)
            for values in zip(blocks["nba", restart], blocks["wnba", restart], strict=True)
        )
    for ((key, restart), (p, y)), row in zip(blocks.items(), saved, strict=True):
        history = "restart" if restart else "continuous"
        n, wins, before, after, slope = audit(p, y)
        if (key, history, len(y), n) != (
            row["sample"],
            row["history"],
            int(row["games"]),
            int(row["affected"]),
        ) or [f"{v:.9f}" for v in scores(p, y).mean(0).flat] != list(row.values())[3:9]:
            raise ValueError("Unexpected road trial scores or counts")
        print(key, history, n, wins, before, after, slope, flush=True)
        if (key == "nba_recent" and slope >= 0) or (key == "transfer" and slope <= 0):
            raise ValueError("Recheck whether one visitor adjustment can help both samples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    run(parser.parse_args().workers)
