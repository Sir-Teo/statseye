"""Bound handball half Brier for averages changing any favorite. See handball_shared.md."""

import numpy as np

from . import handball_mixtures, handball_quality, handball_shared
from .sports import SEASONS, inputs, paired_models


def vertices(gaps):
    """Simplex vertices and edge crossings on the other side of the baseline pick."""
    if gaps[0] == 0:
        raise ValueError("Tied baseline pick")
    distance = np.sign(gaps[0]) * gaps
    weights = np.eye(len(gaps))
    for i in np.flatnonzero(distance <= 0):
        yield weights[i]
        if distance[i] < 0:
            for j in np.flatnonzero(distance > 0):
                fraction = distance[j] / (distance[j] - distance[i])
                yield fraction * weights[i] + (1 - fraction) * weights[j]


def lower_bound(linear, gram, points):
    """Certify a positive minimum using a tangent to the summed half Brier change."""
    x = points[np.argmin(points @ linear + (points @ gram * points).sum(axis=1))]
    for _ in range(32):
        gradient = linear + 2 * gram @ x
        other = points[np.argmin(points @ gradient)]
        bound = other @ gradient - x @ gram @ x
        if bound > 1e-6:
            return bound
        # Frank-Wolfe step with exact line search. Only the bound above
        # certifies the claim, regardless of how close x is to the minimum.
        direction = other - x
        curvature = direction @ gram @ direction
        if curvature <= 0:
            break
        x = x + np.clip(-(direction @ gradient) / (2 * curvature), 0, 1) * direction
    raise ValueError("Could not certify a higher half Brier for every change of favorite")


def bounds(p, y):
    """Forecasts are games × methods × outcomes, with the control first."""
    if (
        not np.isfinite(p).all()
        or (p < 0).any()
        or (p[:, :, 1] >= 1 / 3).any()
        or (abs(p.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Expected valid probabilities with draws below one third")
    residual = p[:, 0] - np.eye(3)[y]
    delta = (p - p[:, :1]).transpose(0, 2, 1).reshape(-1, p.shape[1])
    linear = residual.ravel() @ delta
    gram = (delta.T @ delta) / 2
    for gaps in p[:, :, 0] - p[:, :, 2]:
        points = list(vertices(gaps))
        if points:
            yield lower_bound(linear, gram, np.asarray(points)) / len(p)


def replay():
    _, _, pairs, outcomes = handball_mixtures.replay((False, False))
    first, cutoff, last = SEASONS["hbl"]
    _, seasons = inputs("hbl", first, last)
    pair, y, _ = paired_models(
        "handball",
        seasons,
        cutoff,
        False,
        handball_shared.Baseline,
        handball_shared.Trial,
        check_inputs=True,
    )
    handball_mixtures.aligned((pairs["records"][:, 0], outcomes), (pair[:, 0], y))
    p = np.stack([pair[:, 0], *(v[:, 1] for v in pairs.values()), pair[:, 1]], axis=1)
    check(p, y, 14, 42)
    new, z, _ = paired_models(
        "handball",
        seasons,
        cutoff,
        False,
        handball_quality.Baseline,
        handball_quality.Trial,
        check_inputs=True,
    )
    handball_mixtures.aligned((p[:, 0], y), (new[:, 0], z))
    check(np.concatenate([p, new[:, 1:]], axis=1), y, 15, 44)


def check(p, y, methods, switches):
    values = list(bounds(p, y))
    if p.shape != (920, methods, 3) or len(values) != switches or min(values) <= 3.4e-7:
        raise ValueError("Recheck continuous handball bounds")
    print(
        "Games, forecasts, possible switches, smallest bound",
        len(p),
        p.shape[1],
        len(values),
        min(values),
    )


if __name__ == "__main__":
    replay()
