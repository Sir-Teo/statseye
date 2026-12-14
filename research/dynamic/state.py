"""Release-time states for opportunity, production and forecast errors."""

from pathlib import Path

import numpy as np

from research.arena.data import require
from research.frontier.counts import get
from research.walkforward.clock import blocks

ROOT = Path(".data/dynamic")
HERE = Path(__file__).parent
DAY = 86400
PRIOR = np.array([0.45, 0.19, 0.11, 0.055, 0.75])


def histories(key, cut, ready, errors, alpha=(0.5, 0.15, 0.035)):
    """Multiple exponential memories. Each observation is inserted at its release."""
    keys, index = np.unique(key, return_inverse=True)
    rates = np.asarray(alpha)[None, :, None]
    state = np.zeros((len(keys), len(alpha), errors.shape[1]))
    times = np.full(len(keys), -np.inf)
    out = np.zeros((len(index), state.shape[1] * state.shape[2]))
    for ts, rows, update in blocks(cut, ready):
        if len(update):
            # If several results arrive between decisions, preserve release order.
            for batch in batches(index, update):
                ids = index[batch]
                prior = state[ids] * (cut[batch] - times[ids] <= 90 * DAY)[:, None, None]
                state[ids] = (1 - rates) * prior + rates * errors[batch, None, :]
                times[ids] = cut[batch]
        ids = index[rows]
        out[rows] = state[ids].reshape(len(rows), -1) * (ts - times[ids] <= 90 * DAY)[:, None]
    return out


def batches(index, update):
    if len(np.unique(index[update])) == len(update):
        yield update
    else:
        for i in update:
            yield np.array([i])


def latent(key, team, x, cut, ready, y, adaptive):
    """Conditional minutes filter plus discounted count and exposure statistics."""
    keys, index = np.unique(key, return_inverse=True)
    n = len(keys)
    _, club = np.unique(team, return_inverse=True)
    previous = np.full(n, -1)
    mu, var = np.full(n, 21.0), np.full(n, 81.0)
    totals, exposure = np.zeros((n, 5)), np.zeros(n)
    lost = get(x, "other_minutes")
    drift = get(x, "min_3") - get(x, "min_10")
    role = get(x, "min_10")
    result = np.empty((len(key), 21))
    flags = np.zeros((len(key), 4), bool)
    for ts, rows, update in blocks(cut, ready):
        # Apply only previous games with known positive minutes.
        if len(update):
            for batch in batches(index, update):
                ids = index[batch]
                old = previous[ids]
                if adaptive:
                    jump = flags[batch].any(axis=1)
                    var[ids] += np.where(jump, 36.0, 3.0)
                    discount = np.where(flags[batch, :2].any(axis=1), 0.55, 0.98)
                else:
                    var[ids] += 3.0
                    discount = np.full(len(batch), 0.98)
                require(np.all((old < 0) | (cut[old] < cut[batch])), "overlapping player results")
                gain = var[ids] / (var[ids] + 36.0)
                mu[ids] += gain * (y[batch, 0] - mu[ids])
                var[ids] *= 1 - gain
                exposure[ids] = exposure[ids] * discount + y[batch, 0]
                totals[ids] = totals[ids] * discount[:, None] + y[batch, 1:]
                previous[ids] = batch
        ids = index[rows]
        old = previous[ids]
        seen = old >= 0
        safe = np.where(seen, old, rows)
        flags[rows] = np.column_stack(
            (
                seen & (club[rows] != club[safe]),
                seen & (ts - cut[safe] >= 14 * DAY),
                seen & (np.abs(lost[rows] - lost[safe]) >= 25),
                np.abs(drift[rows]) >= 5,
            )
        )
        # Integrate prior pseudo-minutes once, independently of the sample count.
        count = exposure[ids] + 75
        rates = (totals[ids] + 75 * PRIOR) / count[:, None]
        minutes = np.where(seen, mu[ids], role[rows])
        result[rows] = np.column_stack(
            (
                minutes,
                np.sqrt(var[ids]),
                np.log(count),
                minutes - role[rows],
                rates,
                rates * minutes[:, None],
                rates * role[rows, None],
                minutes * lost[rows],
                minutes**2,
            )
        )
    require(np.isfinite(result).all(), "nonfinite latent state")
    return result, flags


def regime(x, state, flags):
    minutes = state[:, 0]
    lost = get(x, "other_minutes")
    shift = get(x, "recent_min") - minutes
    return np.column_stack(
        (
            flags,
            flags * minutes[:, None],
            flags * shift[:, None],
            flags * lost[:, None],
            state[:, 4:9] * shift[:, None],
            np.clip(shift, -6, 6),
            np.minimum(minutes, 12),
            np.maximum(minutes - 30, 0),
            (minutes - 25) ** 2 * get(x, "fraction"),
            np.minimum(lost, 60),
            lost * get(x, "fraction"),
            lost * np.maximum(minutes - 25, 0),
        )
    )
