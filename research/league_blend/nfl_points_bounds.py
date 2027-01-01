"""Verify the NFL restart half Brier bound. See nfl_points.md."""

import csv
from functools import partial
from pathlib import Path

import numpy as np

from .nfl_points import Baseline, Trial
from .paired import clipped_brier_bound
from .report import scores
from .sports import SEASONS, inputs, paired_models


def main():
    _, cutoff, end = SEASONS["nfl"]
    sport, seasons = inputs("nfl", cutoff, end)
    path = []
    pair, y, _ = paired_models(
        sport, seasons, cutoff, True, Baseline, partial(Trial, path=path), check_inputs=True
    )
    with Path(__file__).with_name("nfl_points.csv").open(newline="") as f:
        control = next(row for row in csv.reader(f) if row[:2] == ["all", "restart"])
    if (
        len(y) != int(control[2])
        or [f"{v:.9f}" for v in scores(pair, y).mean(0).flat] != control[4:10]
    ):
        raise ValueError("Unexpected restart coverage or scores")
    step, cap = np.asarray(path).T
    print("Games at the cap", np.count_nonzero(abs(step) > cap))
    for label, change in (("before", step), ("after", np.clip(step, -cap, cap))):
        bound = clipped_brier_bound(pair, y, change, cap)
        print("Scaling", label, "clipping, half Brier lower bound", bound)
        if not bound > 0:
            raise ValueError("A smaller adjustment cannot be ruled out")


if __name__ == "__main__":
    main()
