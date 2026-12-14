"""Streaming calibration of ordered discrete probability distributions (fit extra)."""

from math import isfinite

import numpy as np


def _matrix(probabilities):
    p = np.asarray(probabilities, dtype=float)
    if (
        p.ndim != 2
        or p.shape[1] < 2
        or not np.isfinite(p).all()
        or (p < 0).any()
        or not np.allclose(p.sum(1), 1, atol=1e-9, rtol=0)
    ):
        raise ValueError("expected one normalized distribution per row")
    return p


class RankCalibration:
    """Estimate and correct bias in the cumulative probability of ordered outcomes.

    Give learn() the *original* probability vectors at result release. The
    caller owns chronology and resolution IDs. The state is one count per
    rank bin, independent of the number and units of the outcomes.
    """

    def __init__(self, bins: int = 10, prior: float = 2000):
        if (
            type(bins) is not int
            or bins < 2
            or not isfinite(prior)
            or prior <= 0
            or prior / bins == 0
        ):
            raise ValueError("invalid rank prior")
        self._counts = np.full(bins, prior / bins)
        self._edges = np.linspace(0, 1, bins + 1)

    @property
    def weights(self):
        return self._counts / self._counts.mean()

    def learn(self, probabilities, indices):
        """Each observed outcome can span several quantile bins. Fractionally count it."""
        p = _matrix(probabilities)
        y = np.asarray(indices)
        if y.shape != (len(p),) or y.dtype.kind not in "iu" or ((y < 0) | (y >= p.shape[1])).any():
            raise ValueError("invalid outcome indices")
        i = np.arange(len(p))
        span = p[i, y]
        if (span == 0).any():
            raise ValueError("observed outcome outside support")
        start = p.cumsum(1)[i, y] - span
        fraction = np.clip((self._edges[None, :] - start[:, None]) / span[:, None], 0, 1)
        # Exact endpoints also handle floating point underflow in the far tail.
        fraction[:, 0] = 0
        fraction[:, -1] = 1
        self._counts += np.diff(fraction, axis=1).sum(0)

    def apply(self, probabilities):
        """Integrate bin densities over each probability atom without deleting tiny tails."""
        p = _matrix(probabilities)
        w = self.weights
        if np.all(w == 1):
            return p.copy()
        start = p.cumsum(1) - p
        result = p * w[-1]
        for edge, delta in zip(self._edges[1:-1], -np.diff(w), strict=True):
            result += delta * np.minimum(np.maximum(edge - start, 0), p)
        if (result < 0).any() or not np.isfinite(result).all():
            raise ArithmeticError("unstable rank transform")
        return result / result.sum(1, keepdims=True)
