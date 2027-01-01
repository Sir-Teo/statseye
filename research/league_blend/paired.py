"""Keep sample sizes, scores and pick changes together for paired historical trials."""

import csv
from pathlib import Path

import numpy as np


def changed_picks(probabilities):
    """Flag any change in the set of joint favorites, even if correct totals agree."""
    pair = probabilities[:, :2]
    favorites = pair == pair.max(2, keepdims=True)
    return np.any(favorites[:, 0] != favorites[:, 1], axis=1)


class VerifyTrial:
    """Compare the shipped forecast with the independent trial on every match."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.reference = self.trial(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        self.reference.learn_day(games)

    def components(self, game):
        q, a, p = super().components(game)
        quick, adaptive, expected = self.reference.components(game)
        if (q, a) != (quick, adaptive) or max(
            abs(x - y) for x, y in zip(p, expected, strict=True)
        ) > 1e-12:
            raise ValueError("Implementation differs from trial")
        return q, a, p


class Comparison:
    def __init__(self):
        self.rows = [
            [
                "sample",
                "history",
                "games",
                "base_half_brier",
                "base_log_loss",
                "base_correct",
                "trial_half_brier",
                "trial_log_loss",
                "trial_correct",
                "net_picks",
            ]
        ]

    def add(self, label, restart, pair):
        if (
            pair.ndim != 3
            or pair.shape[1:] != (2, 3)
            or not len(pair)
            or not np.isfinite(pair).all()
        ):
            raise ValueError("Expected a finite pair of scores for every game")
        old, new = pair.mean(0)
        change = (pair[:, 1, 2] - pair[:, 0, 2]).sum()
        row = [
            str(label),
            "restart" if restart else "continuous",
            str(len(pair)),
            *(f"{x:.9f}" for x in (*old, *new)),
            f"{change:g}",
        ]
        self.rows.append(row)
        print(*row, flush=True)
        return bool((new[:2] < old[:2]).all())

    def check(self, source):
        path = Path(source).with_suffix(".csv")
        with path.open(newline="") as f:
            if self.rows != list(csv.reader(f)):
                raise ValueError(f"Coverage or scores changed from {path.name}")


def loss_slopes(pair, outcomes):
    """Derivatives at the baseline along a straight line to the trial probabilities.

    A nonnegative mean derivative rules out improvement by a smaller positive
    blend weight for that convex loss. Require the entire segment to stay
    above the observed-outcome log floor so the convexity argument applies.
    """
    p = np.asarray(pair, dtype=float)
    y = np.asarray(outcomes)
    if (
        p.ndim != 3
        or not len(p)
        or p.shape[1:] != (2, 3)
        or y.shape != (len(p),)
        or not np.issubdtype(y.dtype, np.integer)
        or (y < 0).any()
        or (y > 2).any()
        or not np.isfinite(p).all()
        or (p < 0).any()
        or (abs(p.sum(2) - 1) > 1e-10).any()
    ):
        raise ValueError("Expected paired forecasts and one outcome per game")
    actual = p[np.arange(len(y)), :, y]
    if (actual <= 1e-9).any():
        raise ValueError("Observed probability reaches the log loss floor")
    shift = p[:, 1] - p[:, 0]
    brier = ((p[:, 0] - np.eye(3)[y]) * shift).sum(1)
    log_loss = (actual[:, 0] - actual[:, 1]) / actual[:, 0]
    return np.column_stack((brier, log_loss))


def adjustment_slopes(pair, y):
    """Fixed draws allow a second path that scales the final log-odds shift."""
    pair, y = np.asarray(pair, dtype=float), np.asarray(y)
    linear = loss_slopes(pair, y)
    if (pair[:, 0, 1] != pair[:, 1, 1]).any() or (pair[:, :, (0, 2)] <= 0).any():
        raise ValueError("Expected fixed draws and positive home and away probabilities")
    home, _, away = pair.transpose(2, 0, 1)
    shift = np.log(home[:, 1] / away[:, 1]) - np.log(home[:, 0] / away[:, 0])
    win = home[:, 0] / (home[:, 0] + away[:, 0])
    logit = np.where(y == 1, 0.0, (win - (y == 0)) * shift)
    return np.column_stack((linear, logit))


def clipped_linear_bound(path):
    """Minimum mean linear change per unit weight on a clipped path.

    Rows contain start, step, symmetric cap and coefficient. Multiply each
    coefficient by clip(start + w*step) - clip(start), average, and divide
    by w. On 0 < w <= 1 the minimum occurs at a breakpoint or at one.
    """
    start, step, cap, gradient = path.T
    active = (step != 0) & (cap > 0)
    if not active.any():
        return 0.0
    first = (-cap[active] - start[active]) / step[active]
    second = (cap[active] - start[active]) / step[active]
    # Each fixture contributes a constant slope between entry and exit.
    enter = np.clip(np.minimum(first, second), 0, 1)
    leave = np.clip(np.maximum(first, second), 0, 1)
    slopes = gradient[active] * step[active]
    points, at = np.unique(np.r_[0, enter, leave, 1], return_inverse=True)
    changes = np.bincount(at, weights=np.r_[0, slopes, -slopes, 0])
    totals = np.cumsum(np.diff(points) * np.cumsum(changes)[:-1])
    return float((totals / points[1:]).min() / len(path))


def clipped_brier_bound(pair, y, step, cap):
    """Lower bound on half Brier change per unit weight for fixed draw odds.

    Scale the change in decisive log odds by 0 < w <= 1 before clipping.
    Setting step equal to the final clipped change also covers scaling
    the adjustment after clipping. See nfl_points.md for the derivation.
    """
    pair, y = np.asarray(pair, float), np.asarray(y)
    step, cap = np.asarray(step, float), np.asarray(cap, float)
    adjustment_slopes(pair, y)
    if (
        step.shape != y.shape
        or cap.shape != y.shape
        or not np.isfinite(step).all()
        or not np.isfinite(cap).all()
        or (cap < 0).any()
    ):
        raise ValueError("Expected one finite step and nonnegative cap per game")
    home, _, away = pair.transpose(2, 0, 1)
    end = np.clip(step, -cap, cap)
    if not np.allclose(
        np.log(home / away)[:, 1] - np.log(home / away)[:, 0], end, rtol=0, atol=1e-12
    ):
        raise ValueError("Clipped path does not reproduce the trial")
    mass = home[:, 0] + away[:, 0]
    outcome = 1.0 - y
    win = home / (home + away)
    speed = win * (1 - win)
    gap = 2 * win - 1
    error = mass[:, None] * gap - outcome[:, None]
    gradient = mass * error[:, 0] * speed[:, 0]
    # The bracket in the second derivative is concave in win. For
    # a negative minimum, bound speed from above by one quarter.
    bracket = (2 * mass[:, None] * speed - gap * error).min(1)
    curvature = mass * 0.25 * np.minimum(0, bracket)
    coefficient = gradient + 0.5 * curvature * end
    return clipped_linear_bound(np.column_stack((np.zeros_like(step), step, cap, coefficient)))
