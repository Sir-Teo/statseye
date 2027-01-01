"""Can averaging handball forecasts improve v44? See handball_balance.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from . import (
    handball,
    handball_away,
    handball_balance,
    handball_confidence,
    handball_draws,
    handball_expectations,
    handball_goals,
    handball_margins,
    handball_schedule,
)
from .paired import Comparison, adjustment_slopes, loss_slopes
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models

Baseline = VERSIONS["v44"][1]
DRAW_TRIALS = {"draws", "balance"}
TRIALS = {
    "expectations": handball_expectations.Trial,
    "strength": handball_margins.Strength,
    "confidence": handball_confidence.Trial,
    "margins": handball_margins.Trial,
    "schedule": handball_schedule.Trial,
    "away": handball_away.Trial,
    "goals": handball_goals.Trial,
    "draws": handball_draws.Trial,
    "balance": handball_balance.Trial,
}


class Audit(Baseline):
    def __init__(self, *, audit, **options):
        super().__init__(**options)
        self.audit = audit

    def components(self, game):
        q, a, p = super().components(game)
        self.audit.append((q, a))
        return q, a, p


def component_pair(base, component):
    """Retain the baseline draw chance and the component's decisive odds."""
    decisive = component[:, 0] + component[:, 2]
    if (decisive <= 0).any():
        raise ValueError("Missing decisive odds")
    trial = base.copy()
    trial[:, (0, 2)] = component[:, (0, 2)] * ((1 - base[:, 1]) / decisive)[:, None]
    return np.stack((base, trial), axis=1)


def aligned(reference, pair):
    for a, b in zip(reference, pair, strict=True):
        if not np.array_equal(a, b):
            raise ValueError("Handball forecasts do not share a control, seasons and outcomes")


def replay(job):
    dev, restart = job
    first, cutoff, last = SEASONS["hbl"]
    if dev:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("hbl", first, last)
    years, records, outcomes = handball.replay(seasons, cutoff, restart)
    base = records[:, 0]
    pairs = {"records": records}
    audit = []
    for name, model in TRIALS.items():
        old = partial(Audit, audit=audit) if name == "expectations" else Baseline
        p, y, labels = paired_models(
            "handball",
            seasons,
            cutoff,
            restart,
            old,
            model,
            draw_change=name in DRAW_TRIALS,
            check_inputs=True,
        )
        aligned((years, outcomes, base), (labels, y, p[:, 0]))
        pairs[name] = p
    for i, name in enumerate(("Quick", "Adaptive")):
        pairs[name] = component_pair(base, np.asarray(audit)[:, i])
    return dev, restart, pairs, outcomes


def record(results, dev, restart, pairs, outcomes):
    slopes = {}
    for name, pair in pairs.items():
        label = name + (" development" if dev else "")
        measure = loss_slopes if name in DRAW_TRIALS else adjustment_slopes
        means = measure(pair, outcomes).mean(0)
        if name not in DRAW_TRIALS:
            slopes[name] = means[0]
        if not dev and not restart and name in {"records", *TRIALS} and not (means > 0).all():
            raise ValueError(f"Recheck the continuous handball mixture conclusion for {name}")
        results.add(label, restart, scores(pair, outcomes))
        row = results.rows[-1]
        if not dev and name not in ("Quick", "Adaptive", "strength"):
            source = "handball" if name == "records" else f"handball_{name}"
            with Path(__file__).with_name(source + ".csv").open() as f:
                saved = [r[1:10] for r in csv.reader(f) if r[:2] == ["all", row[1]]]
            if saved != [row[1:]]:
                raise ValueError(f"Unexpected scores for {name}")
        row.extend(f"{x:.9f}" for x in means)
        slope = 0.0  # adjustment_slopes verifies that the draw chance is unchanged.
        if name in DRAW_TRIALS:
            row.append("")
            draw = pair[:, 0, 1]
            slope = (2 * (draw - (outcomes == 1)) * (pair[:, 1, 1] - draw)).mean()
            if not dev and not restart and not slope > 0:
                raise ValueError(f"Recheck continuous draw error for {name}")
        row.append(f"{slope:.9f}")
    return slopes


def check_joint_brier(slopes):
    """Test a positive sum of the two Brier changes, using the same weights in both histories."""
    restart, continuous = slopes[True], slopes[False]
    expected = {"records", "Quick", "Adaptive", *TRIALS} - DRAW_TRIALS
    if restart.keys() != expected or continuous.keys() != expected:
        raise ValueError("Incomplete fixed-draw comparison")
    # 0.06 lies strictly between the lower bound set by Adaptive and the
    # upper bound set by the margin rating. This is a diagnostic only.
    for name in sorted(expected):
        joint = continuous[name] + 0.06 * restart[name]
        if not joint > 0:
            raise ValueError(f"Recheck the joint handball mixture conclusion for {name}")
        print("Joint Brier derivative", name, f"{joint:.12f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].extend(["brier_slope", "log_slope", "log_odds_slope", "draw_slope"])
    slopes = {}
    with ProcessPoolExecutor(args.workers) as pool:
        jobs = [(d, r) for d in (True, False) for r in (True, False)]
        for dev, restart, pairs, outcomes in pool.map(replay, jobs):
            block = record(results, dev, restart, pairs, outcomes)
            if not dev:
                slopes[restart] = block
    check_joint_brier(slopes)
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
