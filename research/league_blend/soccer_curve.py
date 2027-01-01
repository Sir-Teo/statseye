"""Evaluate a draw curve based on the final soccer matchup. See soccer_curve.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import draw_edge, draws
from .paired import changed_picks, loss_slopes
from .sports import VERSIONS

Baseline = VERSIONS["v43"][1]


def adjust(p, pace):
    if pace is None or p.draw >= 1 / 3:
        return p
    gap = (p.home - p.away) / (p.home + p.away)
    target = 0.29 * (1 - gap**2) * (1 + 0.05 * gap) / pace**0.25
    shift = min((1 / 3 - p.draw) / 2, _clip(0.15 * (target - p.draw), 0.025))
    draw = p.draw + shift
    factor = (1 - draw) / (p.home + p.away)
    return Chances(p.home * factor, draw, p.away * factor)


class Trial(Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        return q, a, adjust(p, self._match(game).soccer_pace)


def breakdown(records):
    """Separate changes in strong favorites from the rest, keeping division weights."""
    buckets = defaultdict(list)
    for group, restart, _, p, y, n in records:
        for label, mask in [(group, n >= 2), ("2-99", n < 100)]:
            if mask.any():
                buckets[label, restart].append((p[mask], y[mask]))
    output = [
        [
            "group",
            "history",
            "matchup",
            "games",
            "affected",
            "draw_rate",
            "base_draw",
            "trial_draw",
            "half_brier_change",
            "log_loss_change",
            "draw_error_change",
            "brier_slope",
            "log_slope",
            "draw_slope",
        ]
    ]
    for (label, restart), arrays in buckets.items():
        pair, y = (np.concatenate(col) for col in zip(*arrays, strict=True))
        delta = np.diff(draw_edge.draw_scores(pair, y), axis=1)[:, 0, [0, 1, 3]]
        d = pair[:, :, 1]
        slope = 2 * (d[:, 0] - (y == 1)) * (d[:, 1] - d[:, 0])
        gap = (pair[:, 0, 0] - pair[:, 0, 2]) / (1 - d[:, 0])
        values = np.column_stack((y == 1, d, delta, loss_slopes(pair, y), slope))
        for name, mask in [
            ("all", np.ones(len(y), bool)),
            ("visitor", gap < 0),
            ("home or tied", gap >= 0),
            ("90% or more", abs(gap) >= 0.8),
            ("below 90%", abs(gap) < 0.8),
        ]:
            if not mask.any():
                continue
            changed = abs(d[mask, 0] - d[mask, 1]) > 1e-12
            output.append(
                [
                    label,
                    "restart" if restart else "continuous",
                    name,
                    str(mask.sum()),
                    str(changed.sum()),
                    *(f"{v:.10f}" for v in values[mask].mean(0)),
                ]
            )
    return output


def run(models, source, description, *, expected, control="soccer_roles.csv", diagnostic=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--breakdown", action="store_true")
    args = parser.parse_args()
    forecasts = partial(draw_edge.forecasts, models=models)
    with ProcessPoolExecutor(args.workers) as pool:
        records = list(pool.map(forecasts, draws.jobs(args.development)))
    rows, issues = draw_edge.summarize(
        (
            (g, r, k, draw_edge.draw_scores(p, y), n, changed_picks(p))
            for g, r, k, p, y, n in records
        ),
        args.development,
        control=control,
    )
    if any(int(r[-1]) for r in rows[1:]):
        raise ValueError("Changed soccer favorite")
    print("Failed comparisons", issues)
    if diagnostic and not args.development:
        diagnostic(records)
    if args.check:
        if issues != expected:
            parser.exit(1, "Unexpected draw curve result\n")
        for suffix, table in [(".csv", rows), ("_breakdown.csv", breakdown(records))]:
            file = Path(source).with_name(Path(source).stem + suffix)
            with file.open(newline="") as stream:
                if table != list(csv.reader(stream)):
                    parser.exit(1, f"Unexpected scores in {file.name}\n")
    elif args.breakdown:
        for row in breakdown(records):
            print(",".join(row))
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    expected = [
        (group, "continuous", metric)
        for group in ("primary", "transfer", "2-99")
        for metric in ("half_brier", "log_loss", "draw_brier")
    ]
    run((Baseline, Trial), __file__, __doc__, expected=expected)
