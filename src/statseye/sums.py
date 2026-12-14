"""Exact discrete allocation conditional on an uncertain aggregate (NumPy fit extra)."""

import numpy as np


def _mass(value):
    p = np.asarray(value, dtype=float)
    if (
        p.ndim != 1
        or not len(p)
        or not np.isfinite(p).all()
        or (p < 0).any()
        or abs(p.sum() - 1) > 1e-10
    ):
        raise ValueError("expected normalized probabilities starting at count zero")
    return p / p.sum()


class SumBridge:
    """Combine independent contributor forecasts with an external total.

    The sum prior is a convolution. A replacement total changes only
    the frequency of the sums, preserving conditional probabilities for
    all allocations at any given sum. Every component starts at zero.
    """

    def __init__(self, components, *, limit=None):
        self._parts = tuple(_mass(p) for p in components)
        if not self._parts:
            raise ValueError("expected nonempty components")
        maximum = sum(len(p) - 1 for p in self._parts)
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("invalid maximum sum")
        self.limit = maximum if limit is None else min(maximum, limit)
        self._prefix = [np.ones(1)]
        for p in self._parts:
            self._prefix.append(np.convolve(self._prefix[-1], p)[: self.limit + 1])
        self.retained = float(self._prefix[-1].sum())
        if not self.retained > 0:
            raise ValueError("no mass within sum limit")

    @property
    def prior(self):
        """Sum probabilities normalized within the configured limit."""
        return self._prefix[-1] / self.retained

    def _weights(self, total, prior=None):
        q = _mass(total)
        if len(q) > self.limit + 1:
            raise ValueError("target extends beyond sum limit")
        q = np.pad(q, (0, self.limit + 1 - len(q)))
        p = self._prefix[-1] if prior is None else prior
        if ((q > 0) & (p == 0)).any():
            raise ValueError("unsupported target total")
        with np.errstate(over="raise"):
            return np.divide(q, p, out=np.zeros_like(q), where=p > 0)

    def probability(self, counts, total):
        """Probability of one ordered allocation under the replacement sum law."""
        x = np.asarray(counts)
        if (
            x.shape != (len(self._parts),)
            or not np.issubdtype(x.dtype, np.integer)
            or (x < 0).any()
        ):
            raise ValueError("expected one nonnegative integer count per component")
        ratio = self._weights(total)
        s = sum(map(int, x))
        if s > self.limit or ratio[s] == 0:
            return 0.0
        result = float(ratio[s])
        for i, p in zip(x, self._parts, strict=True):
            if i >= len(p):
                return 0.0
            result *= float(p[i])
        return result

    def marginals(self, total):
        """Exact posterior distribution of each contributor, in original order."""
        message = self._weights(total)
        result = []
        for j in range(len(self._parts) - 1, -1, -1):
            p = self._parts[j]
            pre = self._prefix[j]
            # Integrate over all possible earlier sums for each value of this part.
            padded = np.pad(message, (0, len(p) + len(pre) - 1 - len(message)))
            prob = p * np.correlate(padded, pre, mode="valid")
            if not np.isclose(prob.sum(), 1, rtol=0, atol=1e-9):
                raise ArithmeticError("allocation lost mass")
            result.append(prob / prob.sum())
            message = np.correlate(padded, p, mode="valid")
        return tuple(reversed(result))

    def leave_one_out(self, total, replacements):
        """Revise each part with its own input independently replaced.

        For part i, condition its supplied replacement on the total using
        all original parts except i. Supply one probability vector of the
        same length per part. The outputs refer to different information
        sets and cannot generally be sampled as a single allocation.
        """
        other = tuple(_mass(p) for p in replacements)
        if len(other) != len(self._parts) or any(
            x.shape != y.shape for x, y in zip(other, self._parts, strict=True)
        ):
            raise ValueError("need one replacement per part on the same count grid")
        cap = self.limit + 1
        suffix = np.ones(1)
        result = []
        for j in range(len(other) - 1, -1, -1):
            rest = np.convolve(self._prefix[j], suffix)[:cap]
            p = other[j]
            full = np.convolve(p, rest)[:cap]
            ratio = self._weights(total, full)
            padded = np.pad(ratio, (0, len(p) + len(rest) - 1 - len(ratio)))
            mass = p * np.correlate(padded, rest, mode="valid")
            if not np.isclose(mass.sum(), 1, rtol=0, atol=1e-9):
                raise ArithmeticError("replacement lost mass")
            result.append(mass / mass.sum())
            suffix = np.convolve(self._parts[j], suffix)[:cap]
        return tuple(reversed(result))

    def sample(self, totals, *, rng):
        """Draw a row of contributor counts for each supplied integer total."""
        remaining = np.asarray(totals)
        if (
            remaining.ndim != 1
            or (remaining.size and not np.issubdtype(remaining.dtype, np.integer))
            or (remaining < 0).any()
            or (remaining > self.limit).any()
        ):
            raise ValueError("expected supported integer totals")
        remaining = remaining.astype(np.intp)
        if (self._prefix[-1][remaining] <= 0).any():
            raise ValueError("unsupported draw")
        out = np.zeros((len(remaining), len(self._parts)), dtype=np.intp)
        for j in range(len(self._parts) - 1, 0, -1):
            p = self._parts[j]
            pre = self._prefix[j]
            # Share a conditional CDF for all rows with the same outstanding sum.
            values, code = np.unique(remaining, return_inverse=True)
            index = values[:, None] - np.arange(len(p))
            valid = (index >= 0) & (index < len(pre))
            cdf = (np.where(valid, pre[np.clip(index, 0, len(pre) - 1)], 0) * p).cumsum(1)
            if (cdf[:, -1] <= 0).any():
                raise ArithmeticError("zero conditional probability")
            cdf /= cdf[:, [-1]]
            out[:, j] = (rng.random((len(code), 1)) >= cdf[code]).sum(1)
            remaining -= out[:, j]
        out[:, 0] = remaining
        return out


def include_absence(chance, conditional):
    """Add a separate absence state to the zero-count cell."""
    if not 0 <= chance <= 1:
        raise ValueError("invalid participation probability")
    p = _mass(conditional) * chance
    p[0] += 1 - chance
    return p


def split_absence(posterior, chance, conditional):
    """Return revised participation and counts given participation.

    Preserve the original mixture of inactive and active zeros. If
    participation becomes impossible, return the original conditional
    law as a placeholder with zero participation.
    """
    original = include_absence(chance, conditional)
    post = _mass(posterior)
    if original.shape != post.shape or ((post > 0) & (original == 0)).any():
        raise ValueError("incompatible posterior support")
    active = _mass(conditional)
    if original[0] > 0:
        post[0] *= chance * active[0] / original[0]
    probability = float(post.sum())
    return min(1.0, probability), post / probability if probability else active
