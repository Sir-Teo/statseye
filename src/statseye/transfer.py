"""CPU replay of local, pooled and other-domain ridge estimates (fit extra)."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class TransferBatch:
    """Forecasts at a common fit boundary, with original row positions."""

    indices: np.ndarray
    boundary: int
    released: dict
    local: np.ndarray
    external: np.ndarray
    pooled: np.ndarray


class _Moments:
    """Centered sums for one source. Merge batches without retaining training rows."""

    def __init__(self, size):
        self.n = 0
        self.mean = np.zeros(size)
        self.scatter = np.zeros((size, size))

    def merge(self, n, mean, scatter):
        if n:
            delta = mean - self.mean
            self.scatter += scatter + np.outer(delta, delta) * (self.n * n / (self.n + n))
            self.mean += delta * (n / (self.n + n))
            self.n += n

    def add(self, rows):
        if len(rows):
            mean = rows.mean(axis=0)
            diff = rows - mean
            self.merge(len(rows), mean, diff.T @ diff)

    def predict(self, x, penalty):
        if not self.n:
            return np.full(len(x), np.nan)
        gram = self.scatter[:-1, :-1]
        variances = np.maximum(np.diag(gram) / self.n, 1e-6)
        beta = np.linalg.solve(gram + penalty * np.diag(variances), self.scatter[:-1, -1])
        out = self.mean[-1] + (x - self.mean[:-1]) @ beta
        if not np.isfinite(out).all():
            raise ArithmeticError("nonfinite ridge estimate")
        return out


def transfer_replay(features, domain, issued, available, target, *, fit_at=None, penalty=500.0):
    """Compare shared, within-domain and leave-one-domain-out models.

    Supply aligned rows with common feature definitions and target units.
    Clocks are signed integer ticks. Each row's optional fit boundary is
    at or before its issue time. Only labels available through the boundary
    enter the moments, including standardization. NaN labels never train.
    Empty training sets give NaN predictions. The intercept is unpenalized.
    """
    x, y = (np.asarray(v, dtype=float) for v in (features, target))
    source = np.asarray(domain)
    cut, release = map(np.asarray, (issued, available))
    fit = cut if fit_at is None else np.asarray(fit_at)
    if x.ndim != 2 or x.shape[1] == 0 or not np.isfinite(x).all():
        raise ValueError("expected a finite feature matrix")
    n, k = x.shape
    if any(v.shape != (n,) for v in (cut, release, fit, source, y)):
        raise ValueError("incompatible rows")
    if any(v.dtype.kind != "i" for v in (cut, release, fit)):
        raise ValueError("expected signed integer clocks")
    if np.any(fit > cut) or np.any(release <= cut):
        raise ValueError("expected fit boundary <= issue < release")
    if source.dtype.kind not in "iuU" or np.isinf(y).any():
        raise ValueError("expected integer or string domains and finite or missing labels")
    if not np.isfinite(penalty) or penalty <= 0:
        raise ValueError("positive penalty required")
    moments = {name: _Moments(k + 1) for name in np.unique(source).tolist()}
    order = np.argsort(fit, kind="stable")
    labels = np.argsort(release, kind="stable")
    labels = labels[np.isfinite(y[labels])]
    times = release[labels]
    start = cursor = 0
    stops = np.flatnonzero(fit[order[1:]] != fit[order[:-1]]) + 1
    for stop in np.append(stops, n) if n else ():
        ix = order[start:stop]
        t = fit[ix[0]]
        end = int(np.searchsorted(times, t, side="right"))
        past = labels[cursor:end]
        pooled = _Moments(k + 1)
        for name, state in moments.items():
            use = past[source[past] == name]
            state.add(np.column_stack((x[use], y[use])))
            pooled.merge(state.n, state.mean, state.scatter)
        local, external = np.empty(len(ix)), np.empty(len(ix))
        for name in np.unique(source[ix]).tolist():
            other = _Moments(k + 1)
            for key, state in moments.items():
                if key != name:
                    other.merge(state.n, state.mean, state.scatter)
            mask = source[ix] == name
            rows = x[ix[mask]]
            local[mask] = moments[name].predict(rows, penalty)
            external[mask] = other.predict(rows, penalty)
        yield TransferBatch(
            ix,
            int(t),
            {k: v.n for k, v in moments.items()},
            local,
            external,
            pooled.predict(x[ix], penalty),
        )
        start, cursor = stop, end
