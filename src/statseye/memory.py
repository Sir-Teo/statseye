"""Exponential histories with separate observation and release clocks (NumPy fit extra)."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class History:
    """Decayed totals in entity, horizon, feature order."""

    numerator: np.ndarray
    exposure: np.ndarray

    def rate(self, prior=0.0, strength=0.0):
        """Shrink toward prior at the given exposure, falling back to prior if empty."""
        center = np.asarray(prior, float)
        weight = np.asarray(strength, float)
        if not np.isfinite(center).all() or not np.isfinite(weight).all() or (weight < 0).any():
            raise ValueError("invalid prior or strength")
        return np.divide(
            self.numerator + weight * center,
            self.exposure + weight,
            out=np.broadcast_to(center, self.numerator.shape).copy(),
            where=self.exposure + weight > 0,
        )


class DecayBank:
    """Store per-feature sums for dense integer entity IDs on one monotone clock.

    Supply increments, not cumulative counts. Timestamp units must match the
    half-lives. Duplicate IDs in one release are additive. One missing member
    of a numerator/exposure pair skips that feature only.
    """

    def __init__(self, entities, features, half_lives):
        h = np.asarray(half_lives, float)
        if (
            any(type(n) is not int or n <= 0 for n in (entities, features))
            or h.ndim != 1
            or not h.size
            or not np.isfinite(h).all()
            or (h <= 0).any()
        ):
            raise ValueError("positive dimensions and half-lives required")
        self._h = h.copy()
        self._state = np.zeros((entities, len(h), features, 2))
        self._last = np.full(entities, np.nan)
        self._clock = -np.inf

    def _request(self, ids, at):
        k = np.asarray(ids)
        if (
            k.ndim != 1
            or not np.issubdtype(k.dtype, np.integer)
            or (k < 0).any()
            or (k >= len(self._last)).any()
        ):
            raise ValueError("invalid entity IDs")
        t = float(at)
        if not np.isfinite(t) or t < self._clock:
            raise ValueError("expected nondecreasing finite clock")
        return k, t

    def _read(self, k, t):
        last = self._last[k]
        age = t - np.where(np.isnan(last), t, last)
        return self._state[k] * np.exp2(-age[:, None] / self._h)[:, :, None, None]

    def release(self, ids, numerator, *, exposure=1.0, observed_at, at):
        """Add a newly available batch, aging each row from observed_at to at."""
        k, t = self._request(ids, at)
        x = np.asarray(numerator, float)
        if x.shape != (len(k), self._state.shape[2]):
            raise ValueError("expected an entity by feature matrix")
        e = np.broadcast_to(np.asarray(exposure, float), x.shape)
        stamp = np.broadcast_to(np.asarray(observed_at, float), (len(k),))
        valid = ~(np.isnan(x) | np.isnan(e))
        if (
            not np.isfinite(stamp).all()
            or (stamp > t).any()
            or np.isinf(x).any()
            or np.isinf(e).any()
            or (e < 0).any()
            or (valid & (e == 0) & (x != 0)).any()
        ):
            raise ValueError("invalid observation time, increment or exposure")
        keys, positions = np.unique(k, return_inverse=True)
        values = np.stack((np.where(valid, x, 0), np.where(valid, e, 0)), axis=-1)
        decay = np.exp2((stamp - t)[:, None] / self._h)
        with np.errstate(over="raise", invalid="raise"):
            state = self._read(keys, t)
            np.add.at(state, positions, values[:, None] * decay[:, :, None, None])
        self._state[keys] = state
        self._last[keys] = t
        self._clock = t

    def snapshot(self, ids, *, at):
        """Read a detached snapshot, advancing the clock without modifying sums."""
        k, t = self._request(ids, at)
        values = self._read(k, t)
        self._clock = t
        return History(values[..., 0], values[..., 1])
