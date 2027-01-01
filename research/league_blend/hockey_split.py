"""Evaluate equal redistribution of automatic draw mass. See hockey_split.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances

from .hockey import BLOCKS, DEV
from .paired import Comparison, VerifyTrial, changed_picks, loss_slopes
from .records import season_check
from .report import scores
from .sports import VERSIONS, inputs, paired_models

Baseline, Current = VERSIONS["v24"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey" and self._mix.draw_mode == "auto"

    def components(self, game):
        q, a, p = super().components(game)
        if not self.enabled or self.prior <= 60 or self.draws or not min(self._match(game).seen):
            return q, a, p
        reduced = p.draw * (0.1 + 0.9 * 0.5 ** ((self.prior - 60) / 10))
        share = (p.draw - reduced) / 2
        return q, a, Chances(p.home + share, reduced, p.away + share)


class Verified(VerifyTrial, Current):
    trial = Trial


def log_gain_bound(slope):
    """Upper bound on the log loss reduction from any fixed probability mixture."""
    # For slope s the second derivative at weight w is (s / (1 - w*s))².
    curvature = np.mean((slope / np.maximum(1, 1 - slope)) ** 2)
    if curvature == 0:
        return 0.0
    weight = np.clip(-slope.mean() / curvature, 0, 1)
    return float(-weight * (slope.mean() + weight * curvature / 2))


def evaluate(job):
    key, (start, cutoff, end), restart, models, after_tie = job
    sport, seasons = inputs("nhl", cutoff if restart else start, end)
    p, y, years = paired_models(
        sport,
        seasons,
        cutoff,
        restart,
        *models,
        draw_change=after_tie,
        preserve_gap=not after_tie,
        check_inputs=True,
    )
    if changed_picks(p).any():
        raise ValueError("Changed an ice hockey favorite")
    if (p[:, 1, 1] <= 0).any() or (not after_tie and (p[:, 1, 1] > p[:, 0, 1]).any()):
        raise ValueError("Invalid automatic draw adjustment")
    draw_error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    if after_tie and key == "primary":
        slopes = loss_slopes(p, y)
        print(
            "Primary log gain bound",
            "restart" if restart else "continuous",
            log_gain_bound(slopes[:, 1]),
        )
        draw_slope = 2 * (p[:, 0, 1] - (y == 1)) * (p[:, 1, 1] - p[:, 0, 1])
        print(
            "Primary mixture slopes",
            "restart" if restart else "continuous",
            *slopes.mean(0),
            draw_slope.mean(),
        )
    values = scores(p, y)
    if not after_tie and not np.allclose(
        np.diff(values[:, :, 0]), 0.75 * np.diff(draw_error), rtol=0, atol=1e-12
    ):
        raise ValueError("Half Brier change differs from draw contribution")
    affected = np.any(p[:, 1] != p[:, 0], axis=1)
    return key, restart, (np.dstack((values, draw_error)), affected, y == 1, p[:, :, 1], years)


def summarize(samples, development, *, after_tie=False, check_control=None):
    if not development:
        for restart in (True, False):
            blocks = [samples[k, restart] for k in ("seventies", "later")]
            samples["transfer", restart] = tuple(map(np.concatenate, zip(*blocks, strict=True)))
    results = Comparison()
    results.rows[0].extend(["base_draw_brier", "trial_draw_brier", "affected", "affected_draws"])
    failed = []
    for (key, restart), (v, affected, draws, probability, years) in samples.items():
        results.add(key, restart, v[:, :, :3])
        results.rows[-1].extend(
            [
                *(f"{x:.12f}" for x in v[:, :, 3].mean(0)),
                str(affected.sum()),
                str((affected & draws).sum()),
            ]
        )
        if affected.any():
            print("Expected draws", *probability.sum(0), "observed", draws.sum())
            if after_tie:
                errors = probability - draws[:, None]
                print("Squared mean error", *errors.mean(0) ** 2, "variance", *errors.var(0))
            improved, bounds = season_check(v[:, :, :3], years)
            print(
                "Improved seasons",
                *improved,
                "of",
                len(np.unique(years)),
                "intervals",
                *bounds.flat,
            )
            late = affected & draws
            if late.any():
                print(
                    "Affected draws",
                    late.sum(),
                    "mean probabilities",
                    *probability[late].mean(0),
                    "extra log loss",
                    (v[late, 1, 1] - v[late, 0, 1]).sum(),
                )
        old, new = v.mean(0)[:, [0, 1, 3]]
        if after_tie:
            if key == "modern" and affected.any():
                failed.append((key, restart))
            if key in ("primary", "transfer") and not (new < old).all():
                failed.append((key, restart))
        elif key == "modern" and not (new < old).all():
            failed.append((key, restart))
        elif key in ("primary", "transfer") and (new > old).any():
            failed.append((key, restart))
    if not development and check_control is not None:
        check_control(results.rows)
    elif not development:
        control = "hockey_split.csv" if after_tie else "density.csv"
        with Path(__file__).with_name(control).open(newline="") as f:
            source = "trial" if after_tie else "base"
            metrics = ["half_brier", "log_loss", "correct"]
            if after_tie:
                metrics.append("draw_brier")
            for old, row in zip(csv.DictReader(f), results.rows[1:], strict=True):
                new = dict(zip(results.rows[0], row, strict=True))
                if any(old[k] != new[k] for k in ("sample", "history", "games")) or any(
                    old[f"{source}_{k}"] != new[f"base_{k}"] for k in metrics
                ):
                    raise ValueError("Unexpected ice hockey coverage or control scores")
    return results, failed


def run(models, source, description, *, after_tie=False, check_control=None, expected_failures=()):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    periods = DEV if args.development else BLOCKS
    if not after_tie and args.check:
        models = (Baseline, Verified)
    jobs = [(k, block, r, models, after_tie) for k, block in periods.items() for r in (True, False)]
    with ProcessPoolExecutor(args.workers) as pool:
        samples = {(k, r): data for k, r, data in pool.map(evaluate, jobs)}
    results, failed = summarize(
        samples, args.development, after_tie=after_tie, check_control=check_control
    )
    if args.check:
        if tuple(failed) != expected_failures:
            parser.exit(1, f"Unexpected ice hockey comparison failures {failed}\n")
        results.check(source)
    else:
        for row in results.rows:
            print(",".join(row))
    print("Failed comparisons", failed)


if __name__ == "__main__":
    run((Baseline, Current), __file__, __doc__)
