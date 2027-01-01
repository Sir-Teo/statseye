"""Compressed dependence between two forecasts, each over two ordered counts."""

import numpy as np

from statseye.copula import ranks


def _table(values):
    p = np.asarray(values, dtype=float)
    if (
        p.ndim != 3
        or min(p.shape[1:]) < 1
        or not (p >= 0).all()
        or not np.allclose(p.sum((1, 2)), 1, atol=1e-10, rtol=0)
    ):
        raise ValueError("expected normalized two-count tables")
    return p


def _bins(shape):
    if (
        not isinstance(shape, tuple)
        or len(shape) != 2
        or any(type(n) is not int or n < 1 for n in shape)
    ):
        raise ValueError("invalid rank grid")
    return shape


def _parts(p, y, bins):
    if bins == 1:
        return np.ones((len(y), 1))
    i = np.arange(len(y))
    span = p[i, y]
    return ranks(np.maximum(p.cumsum(1)[i, y] - span, 0), span, bins)


def observed_ranks(tables, first, second, *, bins=(3, 3)):
    """Return a vector per observed count pair for RankCopula.learn.

    Rank the first count and then rank the second conditional on the
    first. Each observation has total weight one. A single bin collapses
    an axis. The original issued joint table must accompany its labels.
    """
    p = _table(tables)
    a, b = _bins(bins)
    x, y = map(np.asarray, (first, second))
    for v, high in zip((x, y), p.shape[1:], strict=True):
        if v.shape != (len(p),) or v.dtype.kind not in "iu" or not ((v >= 0) & (v < high)).all():
            raise ValueError("invalid outcome")
    i = np.arange(len(p))
    if not (p[i, x, y] > 0).all():
        raise ValueError("outcome outside support")
    margin = p.sum(2)
    u = _parts(margin, x, a)
    v = _parts(p[i, x] / margin[i, x, None], y, b)
    return (u[:, :, None] * v[:, None, :]).reshape(len(p), a * b)


def rank_mass(table, *, bins=(3, 3)):
    """Return masses indexed by both counts and a flattened rank cell.

    Summing over cells gives the original distribution. Summing over
    outcomes gives equal mass in each cell. Use this factor to project
    events without materializing a four-dimensional outcome table.
    """
    p = _table(np.asarray(table)[None])[0]
    a, b = _bins(bins)

    def split(prob, n):
        if n == 1:
            return prob[..., None]
        span = prob > 0
        out = np.zeros((*prob.shape, n))
        start = np.maximum(prob.cumsum(-1) - prob, 0)
        out[span] = prob[span, None] * ranks(start[span], prob[span], n)
        return out

    margin = p.sum(1, keepdims=True)
    conditional = np.divide(p, margin, out=np.zeros_like(p), where=margin > 0)
    first = split(margin[:, 0], a)
    second = split(conditional, b)
    return (first[:, None, :, None] * second[:, :, None, :]).reshape(*p.shape, a * b)


def conditional_counts(table, density, evidence, *, bins=(3, 3)):
    """Condition one side on a rank vector from the other side.

    Supply the density with evidence on the row axis. Evidence can
    represent an exact outcome or any supported event on that side.
    It is a scenario input unless the observation is already available.
    """
    mass = rank_mass(table, bins=bins)
    d, w = map(lambda v: np.asarray(v, dtype=float), (density, evidence))
    if (
        d.ndim != 2
        or d.shape[1] != mass.shape[2]
        or w.shape != (len(d),)
        or not len(d)
        or not ((d >= 0).all() and (w >= 0).all())
        or not np.isclose(w.sum(), 1, atol=1e-10, rtol=0)
        or not all(np.allclose(d.mean(axis), 1, atol=1e-10, rtol=0) for axis in (0, 1))
    ):
        raise ValueError("invalid rank density or evidence")
    result = mass @ (w @ d)
    return result / result.sum()
