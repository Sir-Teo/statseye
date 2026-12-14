"""Exact distributions of three linked counts and a constrained subset (fit extra)."""

import numpy as np

from .copula import _portions


def _density(x, n):
    d = np.asarray(x, dtype=float)
    if (
        d.shape != (n, n)
        or n < 2
        or not np.isfinite(d).all()
        or (d < 0).any()
        or any(not np.allclose(d.mean(axis), 1.0, atol=1e-10, rtol=0) for axis in (0, 1))
    ):
        raise ValueError("expected square nonnegative rank density with uniform margins")
    return d


def fit_rank_cube(ab, ac, bc, *, iterations=500):
    """Fit a probability table with three specified pairwise rank densities.

    Inputs are density ratios relative to uniform independent rank bins.
    Axes are in argument order. Incompatible or unresolved targets raise
    instead of silently substituting a different dependence model.
    """
    if type(iterations) is not int or iterations < 1 or np.ndim(ab) != 2:
        raise ValueError("invalid fit dimensions or iteration limit")
    n = len(ab)
    targets = [_density(d, n) / n**2 for d in (bc, ac, ab)]
    table = np.full((n, n, n), 1.0 / n**3)
    for _ in range(iterations):
        for axis, target in enumerate(targets):
            current = table.sum(axis)
            if ((current == 0) & (target > 0)).any():
                raise ValueError("incompatible pairwise supports")
            ratio = np.divide(target, current, out=np.zeros_like(current), where=current > 0)
            table *= np.expand_dims(ratio, axis)
        if all(np.max(abs(table.sum(j) - t)) < 1e-12 for j, t in enumerate(targets)):
            return table
    raise ValueError("pairwise fit did not converge")


class CountTriple:
    """Three discrete counts coupled by a joint probability table on rank bins.

    Counts start at zero. Each marginal is split fractionally across its
    equal-probability bins. Counts are independent conditional on bin IDs.
    """

    def __init__(self, a, b, c, cube):
        x = np.asarray(cube, dtype=float)
        if (
            x.ndim != 3
            or len(x) < 1
            or x.shape != (len(x),) * 3
            or not np.isfinite(x).all()
            or (x < 0).any()
        ):
            raise ValueError("invalid probability cube")
        n = len(x)
        for axis in range(3):
            if not np.allclose(
                x.sum(tuple(k for k in range(3) if k != axis)), 1 / n, rtol=0, atol=1e-10
            ):
                raise ValueError("nonuniform rank margin")
        self._cube = x.copy()
        self._parts = (
            tuple(_portions(p, n).T * n for p in (a, b, c))
            if n > 1
            else tuple(_portions(p, 2).sum(1)[None, :] for p in (a, b, c))
        )
        self.shape = tuple(m.shape[1] for m in self._parts)

    def probability(self, a, b, c):
        """Probability of a specified vector, zero outside the count supports."""
        values = (a, b, c)
        if any(isinstance(v, bool) or not isinstance(v, (int, np.integer)) for v in values):
            raise ValueError("expected integer outcomes")
        if any(v < 0 or v >= n for v, n in zip(values, self.shape, strict=True)):
            return 0.0
        left, middle, right = self._parts
        return float(left[:, a] @ (self._cube @ right[:, c]) @ middle[:, b])

    def sum_mass(self):
        """Exact marginal of the sum without building the full count grid."""
        a, b, c = self._parts
        n = len(a)
        bc = np.array([np.convolve(u, v) for u in b for v in c])
        other = self._cube.reshape(n, n * n) @ bc
        p = sum(np.convolve(u, v) for u, v in zip(a, other, strict=True))
        return p / p.sum()

    def sample(self, size, *, rng):
        """Draw aligned component counts with a caller-owned NumPy generator."""
        if type(size) is not int or size < 0:
            raise ValueError("expected nonnegative integer sample size")
        bins = np.unravel_index(
            rng.choice(self._cube.size, size, p=self._cube.ravel() / self._cube.sum()),
            self._cube.shape,
        )
        result = np.empty((size, 3), int)
        for j, (ids, m) in enumerate(zip(bins, self._parts, strict=True)):
            for i in np.unique(ids):
                pos = np.flatnonzero(ids == i)
                result[pos, j] = rng.choice(m.shape[1], size=len(pos), p=m[i] / m[i].sum())
        return result


def subset_joint(total, subset, density, *, units=1):
    """Joint mass satisfying total >= units * subset, retaining the total marginal.

    Renormalizes each positive total row on legal outcomes. The original
    subset marginal may change. Infeasible rows are rejected.
    """
    if type(units) is not int or units <= 0 or np.ndim(density) != 2:
        raise ValueError("invalid subset units or density")
    n = len(density)
    d = _density(density, n)
    a, b = _portions(total, n), _portions(subset, n)
    joint = a @ d @ b.T
    minimum = np.arange(len(b)) * min(units, len(a))
    joint[np.arange(len(a))[:, None] < minimum] = 0
    prob = joint.sum(1)
    target = a.sum(1)
    if ((prob == 0) & (target > 0)).any():
        raise ValueError("no feasible subset for a positive total")
    return (
        np.divide(joint, prob[:, None], out=np.zeros_like(joint), where=prob[:, None] > 0)
        * target[:, None]
    )


def balanced_subset(total, subset, *, units=1, reserve=0.001, weighted=False):
    """Couple counts while retaining feasible tail probabilities of a subset.

    Preserve the total. Cap each positive subset survival by (1 - reserve)
    times available total survival at the minimum feasible score. A zero
    reserve permits binding constraints and structural zero probabilities.
    Assign larger subset counts first, splitting remaining eligible mass
    proportionally or with assignment odds proportional to (1 + total).
    """
    if type(units) is not int or units <= 0 or not 0 <= reserve < 1:
        raise ValueError("invalid units or reserve")
    a = _portions(total, 2).sum(1)
    b = _portions(subset, 2).sum(1)
    a /= a.sum()
    b /= b.sum()
    result = np.zeros((len(a), len(b)))
    remaining = a.copy()
    cap = a[::-1].cumsum()[::-1]
    target = b[::-1].cumsum()[::-1]
    maximum = min(len(b) - 1, (len(a) - 1) // units)
    already = 0.0
    for j in range(maximum, 0, -1):
        start = j * units
        goal = min(target[j], (1 - reserve) * cap[start])
        row = remaining[start:]
        available = row.sum()
        amount = np.clip(goal - already, 0, available)
        if not amount:
            continue
        if weighted and amount < available:
            # The log odds of assignment differ by a fixed log weight.
            # Newton on the concave sum, initialized at its lower bound.
            w = 1.0 + np.arange(start, len(a))
            odds = (amount / (available - amount)) / w[-1]
            for _ in range(16):
                inv = 1 / (1 + w * odds)
                take = row * (w * odds * inv)
                delta = amount - take.sum()
                if abs(delta) <= 1e-13 * amount:
                    break
                odds += delta / (row @ (w * inv * inv))
            if abs(delta) > 1e-11 * amount:
                raise ValueError("weighted allocation did not converge")
        else:
            take = row * (amount / available)
        take = np.minimum(take, row)
        result[start:, j] = take
        row -= take
        already += take.sum()
    result[:, 0] = remaining
    return result
