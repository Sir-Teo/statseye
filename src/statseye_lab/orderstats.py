"""Link two count distributions using shared or reversed order statistics."""

from math import comb, isfinite
from numbers import Real

import numpy as np

from statseye.calibration import _matrix


def order_laws(probabilities, draws=4):
    """Return (row, rank, outcome) masses for ascending ranks of iid draws.

    Each outcome occupies an interval of the inverse CDF. Integrate the
    beta rank densities by quadrature exact for degree draws - 1. Working
    with interval widths avoids subtracting nearly identical CDFs.
    """
    if type(draws) is not int or not 2 <= draws <= 32:
        raise ValueError("expected 2 to 32 draws")
    p = _matrix(probabilities)
    p = p / p.sum(1, keepdims=True)
    left = np.maximum(0, p.cumsum(1) - p)
    right = np.maximum(0, p[:, ::-1].cumsum(1)[:, ::-1] - p)
    out = np.zeros((len(p), draws, p.shape[1]))
    nodes, weights = np.polynomial.legendre.leggauss((draws + 1) // 2)
    for t, w in zip(nodes, weights, strict=True):
        u = left + p * ((1 + t) / 2)
        v = right + p * ((1 - t) / 2)
        for j in range(draws):
            out[:, j] += (
                (w * 0.5 * draws * comb(draws - 1, j)) * p * (u**j) * (v ** (draws - 1 - j))
            )
    return out


def _laws(values):
    x = np.asarray(values, dtype=float)
    if (
        x.ndim != 3
        or min(x.shape[1:]) < 2
        or not (x >= 0).all()
        or not np.allclose(x.sum(2), 1, atol=1e-10, rtol=0)
    ):
        raise ValueError("expected one probability distribution per rank")
    return x


def _align(left, right, strength):
    a, b = _laws(left), _laws(right)
    if a.shape[:2] != b.shape[:2]:
        raise ValueError("expected aligned rows and ranks")
    s = np.asarray(strength)
    if (
        s.dtype.kind not in "iuf"
        or s.shape not in ((), (len(a),))
        or not ((s >= -1) & (s <= 1)).all()
    ):
        raise ValueError("invalid strength")
    s = np.broadcast_to(s.astype(float), (len(a),))[:, None, None]
    match = np.where(s < 0, b[:, ::-1], b)
    return a, b, match, s


def superiority(left, right, strength):
    """P(left > right) minus P(right > left), in linear time in the count range.

    Count supports must have the same origin, spacing and length.
    """
    a, b, match, s = _align(left, right, strength)
    if a.shape != b.shape:
        raise ValueError("unaligned count supports")

    def balance(x, y):
        return (x * (y.cumsum(-1) - y) - y * (x.cumsum(-1) - x)).sum(-1)

    w = abs(s[:, 0, 0])
    return (1 - w) * balance(a.mean(1), b.mean(1)) + w * balance(a, match).mean(1)


def couple(left, right, strength):
    """Mix independent rank draws with equal (positive) or reversed (negative) ranks.

    Inputs may be transformed by different stochastic kernels before
    coupling. The output preserves both rank-averaged marginal forecasts.
    Strength can be one scalar or one value per pair, in [-1,1].
    """
    a, b, match, s = _align(left, right, strength)
    linked = a.transpose(0, 2, 1) @ match / a.shape[1]
    base = a.mean(1)[:, :, None] * b.mean(1)[:, None, :]
    return (1 - abs(s)) * base + abs(s) * linked


def likelihood_ratios(left, right, first, second):
    """Per-row negative and positive endpoint likelihoods relative to independence."""
    a, b = _laws(left), _laws(right)
    if a.shape[:2] != b.shape[:2]:
        raise ValueError("expected aligned rows and ranks")

    def observed(x, y):
        y = np.asarray(y)
        if (
            y.shape != (len(x),)
            or y.dtype.kind not in "iu"
            or not ((y >= 0) & (y < x.shape[2])).all()
        ):
            raise ValueError("invalid outcomes")
        v = x[np.arange(len(x)), :, y]
        m = v.mean(1, keepdims=True)
        if (m <= 0).any():
            raise ValueError("unobserved support")
        return v / m

    u, v = observed(a, first), observed(b, second)
    return np.column_stack(((u * v[:, ::-1]).mean(1), (u * v).mean(1)))


def fit_strength(ratios, *, penalty=10.0):
    """Fit one signed weight from previously released endpoint likelihood ratios."""
    data = np.asarray(ratios, dtype=float)
    if data.ndim != 2 or data.shape[1] != 2 or not (np.isfinite(data) & (data >= 0)).all():
        raise ValueError("expected two nonnegative finite ratios per pair")
    if (
        isinstance(penalty, bool)
        or not isinstance(penalty, Real)
        or not isfinite(penalty)
        or penalty <= 0
    ):
        raise ValueError("invalid penalty")
    best = answer = 0.0
    for sign, r in zip((-1, 1), data.T, strict=True):
        diff = r - 1
        if diff.sum() <= 0:
            continue
        low, high = 0.0, 1.0
        for _ in range(48):
            w = (low + high) * 0.5
            if (diff / ((1 - w) + w * r)).sum() > 2 * penalty * w:
                low = w
            else:
                high = w
        gain = np.log((1 - low) + low * r).sum() - penalty * low**2
        if gain > best:
            best, answer = gain, sign * low
    return answer
