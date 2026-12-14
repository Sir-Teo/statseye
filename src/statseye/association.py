"""Transport binary association to new marginal forecasts (fit extra)."""

import numpy as np


def binary_joint(first, second, log_odds_ratio):
    """Return (..., 2, 2) masses indexed by the two Boolean outcomes.

    Keep both event probabilities fixed. A zero log odds ratio gives
    independence. Deterministic margins have only one possible table.
    Parameters follow NumPy broadcasting. Extreme associations may put
    cells below machine resolution.
    """
    p, q, z = np.broadcast_arrays(
        *(np.asarray(v, dtype=float) for v in (first, second, log_odds_ratio))
    )
    if not (np.isfinite(z).all() and ((p >= 0) & (p <= 1) & (q >= 0) & (q <= 1)).all()):
        raise ValueError("expected probabilities and finite log odds ratios")
    # Avoid dropping tiny q when the first outcome is certain and 1 - q rounds to 1.
    low = np.where(p == 1, q, np.maximum(p - (1 - q), 0.0))
    empty = np.maximum((1 - q) - p, 0.0)
    width = np.minimum(np.minimum(p, 1 - p), np.minimum(q, 1 - q))
    a, b = np.maximum(p - q, 0.0), np.maximum(q - p, 0.0)
    # The two diagonal cells increase by t from their lower bounds.
    # The off-diagonal cells increase by width - t from theirs.
    left = np.zeros_like(width)
    right = width.copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        for _ in range(56):
            t = 0.5 * (left + right)
            s = width - t
            value = np.log(low + t) + np.log(empty + t) - np.log(a + s) - np.log(b + s)
            go = (width > 0) & (value < z)
            left = np.where(go, t, left)
            right = np.where(go, right, t)
    t = 0.5 * (left + right)
    s = width - t
    return np.stack([empty + t, b + s, a + s, low + t], axis=-1).reshape(p.shape + (2, 2))


class JointMixture:
    """Sequential likelihood weights for competing binary associations.

    Use one model per population. Supply tables of shape (n, k, 2, 2)
    in fixed candidate order. The caller releases outcomes exactly once,
    using the tables stored when the prediction was made. Replay after
    revisions. All candidates must agree on both marginal probabilities.
    """

    def __init__(self, k):
        if type(k) is not int or k < 1:
            raise ValueError("expected a positive number of candidates")
        self._log = np.zeros(k)

    @property
    def weights(self):
        w = np.exp(self._log - self._log.max())
        return w / w.sum()

    def _tables(self, tables):
        v = np.asarray(tables, dtype=float)
        if (
            v.ndim != 4
            or v.shape[1:] != (len(self._log), 2, 2)
            or not (v >= 0).all()
            or not np.allclose(v.sum((2, 3)), 1, atol=1e-12, rtol=0)
        ):
            raise ValueError("expected normalized candidate tables")
        for axis in (2, 3):
            margins = v.sum(axis)
            if not np.allclose(margins, margins[:, :1], atol=1e-12, rtol=0):
                raise ValueError("inconsistent candidate margins")
        return v

    def predict(self, tables):
        v = self._tables(tables)
        return np.einsum("i,nij->nj", self.weights, v.reshape(len(v), len(self._log), 4)).reshape(
            -1, 2, 2
        )

    def update(self, tables, first, second):
        v = self._tables(tables)
        a, b = map(np.asarray, (first, second))
        for label in (a, b):
            if label.shape != (len(v),) or not np.isin(label, [0, 1]).all():
                raise ValueError("expected one binary outcome per forecast")
        probability = v[np.arange(len(v)), :, a.astype(int), b.astype(int)]
        with np.errstate(divide="ignore"):
            updated = self._log + np.log(probability).sum(0)
        if not np.isfinite(updated).any():
            raise ValueError("no candidate supports the observations")
        self._log = updated
