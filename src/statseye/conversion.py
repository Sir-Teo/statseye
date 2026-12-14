"""Count successful opportunities with fixed or uncertain conversion rates."""

import numpy as np

from .remainder import _mass


def conversion_joint(opportunities, rate, *, concentration=None):
    """Return P(chances=n, successes=k) for each input row, using NumPy.

    Each row of opportunities is a probability vector on 0 through M.
    Conditional on a common rate, chances convert independently. A positive
    concentration uses a beta-distributed rate shared within the row, with
    shapes rate*concentration and (1-rate)*concentration. Rates zero and
    one are deterministic limits. A batch takes O(rows * M**2) memory.
    """
    p = _mass(opportunities)
    rate = np.asarray(rate, dtype=float)
    if rate.shape not in ((), (len(p),)) or not ((rate >= 0) & (rate <= 1)).all():
        raise ValueError("expected one rate per row or a scalar in [0,1]")
    if concentration is not None:
        c = np.asarray(concentration, dtype=float)
        if c.ndim or not np.isfinite(c) or c <= 0:
            raise ValueError("expected a positive finite concentration")
        concentration = float(c)
    r = rate.reshape(-1, 1)
    n, size = p.shape
    out = np.zeros((n, size, size))
    out[:, 0, 0] = 1
    k = np.arange(size)
    for a in range(1, size):
        prev = out[:, a - 1, :a]
        # Posterior predictive transition after a-1 opportunities.
        success = (
            r
            if concentration is None or a == 1
            else (r * concentration + k[:a]) / (concentration + (a - 1))
        )
        out[:, a, 1 : a + 1] = prev * success
        out[:, a, :a] += prev * (1 - success)
    out *= p[:, :, None]
    return out


class ConversionHistory:
    """Static release index for bounded counts. All times are signed integers.

    Each record is one completed participant event, once. Exact release ties
    keep input order. Separate sports or unrelated measurements need separate
    indexes. Pass the as-of cutoff for each query, e.g. the last refit time.
    """

    def __init__(self, entities, chances, successes, released):
        ids, a, b, t = map(np.asarray, (entities, chances, successes, released))
        if (
            ids.ndim != 1
            or ids.dtype.kind not in "iU"
            or any(v.shape != ids.shape or v.dtype.kind != "i" for v in (a, b, t))
            or (b < 0).any()
            or (a < b).any()
        ):
            raise ValueError(
                "expected aligned entities, nonnegative integer counts and release times"
            )
        order = np.argsort(t, kind="stable")
        groups = {}
        for i in order:
            groups.setdefault(ids[i], []).append(i)
        a, b = a.astype(float), b.astype(float)
        x = np.column_stack((a, b, a * a, b * b))

        def index(rows):
            return t[rows], np.vstack([np.zeros(4), x[rows].cumsum(0)])

        self._groups = {key: index(rows) for key, rows in groups.items()}
        self._all = index(order)

    @staticmethod
    def _requests(at):
        t = np.asarray(at)
        if t.ndim != 1 or t.dtype.kind != "i":
            raise ValueError("expected integer cutoffs")
        return t

    def pooled(self, at):
        """Overall conversion fractions through each cutoff. Default .5 before any chances."""
        stamps, sums = self._all
        n = np.searchsorted(stamps, self._requests(at), side="right")
        return np.divide(sums[n, 1], sums[n, 0], out=np.full(len(n), 0.5), where=sums[n, 0] > 0)

    def summary(self, entities, at, *, window=15, strength=100.0):
        """Per row, return n, means and population SDs of chances and successes, and rate."""
        t = self._requests(at)
        ids = np.asarray(entities)
        if (
            ids.shape != t.shape
            or ids.dtype.kind not in "iU"
            or type(window) is not int
            or window < 1
            or np.ndim(strength) != 0
            or not np.isfinite(strength)
            or strength <= 0
        ):
            raise ValueError("invalid entity requests, window or prior weight")
        by_key = {}
        for i, key in enumerate(ids):
            by_key.setdefault(key, []).append(i)
        n = np.zeros(len(ids), int)
        raw = np.zeros((len(ids), 4))
        for key, rows in by_key.items():
            if key not in self._groups:
                continue
            stamps, sums = self._groups[key]
            end = np.searchsorted(stamps, t[rows], side="right")
            start = np.maximum(0, end - window)
            n[rows] = end - start
            raw[rows] = sums[end] - sums[start]
        means = raw / np.maximum(n[:, None], 1)
        sd = np.sqrt(np.maximum(0, means[:, 2:] - means[:, :2] ** 2))
        rate = (raw[:, 1] + strength * self.pooled(t)) / (raw[:, 0] + strength)
        return np.column_stack((n, means[:, :2], sd, rate))

    def predict(
        self, opportunities, entities, at, *, window=15, strength=100.0, concentration=None
    ):
        """Forecast the joint distribution from chance laws and as-of histories."""
        r = self.summary(entities, at, window=window, strength=strength)[:, -1]
        return conversion_joint(opportunities, r, concentration=concentration)
