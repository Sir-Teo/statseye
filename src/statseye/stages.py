"""Delayed categorical forecasts and log loss for successive binary questions."""

from dataclasses import dataclass
from math import isfinite
from numbers import Real

import numpy as np


def _outcomes(values, n, classes, pending=None):
    y = np.asarray(values)
    if y.shape != (n,) or y.dtype.kind not in "iu":
        raise ValueError("expected one integer outcome per issue")
    valid = (y >= 0) & (y < classes)
    if pending is not None:
        valid |= pending & (y == -1)
    if not valid.all():
        raise ValueError("unknown class")
    return y.astype(np.intp)


def _counts(context, issued, released, valid, target):
    """Prefix sums within grouping, with releases sorted ahead of equal-time issues."""
    n = len(issued)
    rows = np.r_[np.flatnonzero(valid), np.arange(n)]
    times = np.concatenate((released[valid], issued))
    keys = context[rows]
    order = np.lexsort((times, *keys.T))
    groups = keys[order]
    starts = np.flatnonzero((groups[1:] != groups[:-1]).any(axis=1)) + 1
    start = np.zeros(len(rows), dtype=np.intp)
    start[starts] = starts
    np.maximum.accumulate(start, out=start)
    width = target.shape[1]
    updates = np.zeros((len(rows), width), dtype=np.int64)
    m = len(rows) - n
    updates[:m] = target[valid]
    sums = np.vstack((np.zeros((1, width), dtype=np.int64), updates[order].cumsum(axis=0)))
    ranks = np.empty_like(order)
    ranks[order] = np.arange(len(order))
    ix = ranks[m:]
    return sums[ix] - sums[start[ix]]


def categorical_replay(context, issued, available, outcomes, *, classes, strength=50.0):
    """Global and increasingly specific class probabilities, in input row order.

    Use integer categories in coarse-to-fine column order. Outcome -1
    skips training at this node, including cases not reaching it. Feedback
    can arrive out of order. Use +inf for pending observations.
    """
    if type(classes) is not int or classes < 2:
        raise ValueError("expected at least two classes")
    if (
        not isinstance(strength, Real)
        or isinstance(strength, bool)
        or not isfinite(strength)
        or strength <= 0
    ):
        raise ValueError("invalid prior weight")
    x = np.asarray(context)
    if x.ndim != 2 or x.dtype.kind not in "biu":
        raise ValueError("expected a categorical matrix")
    n, depth = x.shape
    t, ready = map(np.asarray, (issued, available))
    if any(v.dtype.kind not in "iuf" or v.shape != (n,) for v in (t, ready)):
        raise ValueError("expected aligned numeric clocks")
    if np.result_type(t, ready).kind == "f" and any(
        v.dtype.kind in "iu" and ((v > 2**53) | (v < -(2**53))).any() for v in (t, ready)
    ):
        raise ValueError("clock precision loss")
    if not np.isfinite(t).all() or not (ready > t).all():
        raise ValueError("feedback must follow issue")
    y = _outcomes(outcomes, n, classes, np.ones(n, bool))
    observed = np.isfinite(ready) & (y >= 0)
    indicator = y[:, None] == np.arange(classes)
    result = np.empty((n, depth + 1, classes))
    for j in range(depth + 1):
        counts = _counts(x[:, :j], t, ready, observed, indicator)
        mass = counts + (strength * result[:, j - 1] if j else 1.0)
        result[:, j] = mass / mass.sum(axis=1, keepdims=True)
    return result


@dataclass(frozen=True, slots=True)
class StageForecast:
    """Row i, column j gives P(pass j | passed all earlier stages)."""

    conditional: np.ndarray

    def __post_init__(self):
        p = np.array(self.conditional, dtype=float, copy=True)
        if p.ndim != 2 or not p.shape[1] or not ((p > 0) & (p < 1)).all():
            raise ValueError("expected conditional probabilities strictly inside (0,1)")
        p.flags.writeable = False
        object.__setattr__(self, "conditional", p)

    @property
    def probabilities(self):
        p = self.conditional
        reached = np.column_stack((np.ones(len(p)), p.cumprod(axis=1)))
        reached[:, :-1] *= 1 - p
        return reached

    def losses(self, outcomes):
        """Log loss per stage. The sum is the joint log loss for each row."""
        p = self.conditional
        y = _outcomes(outcomes, len(p), p.shape[1] + 1)[:, None]
        stage = np.arange(p.shape[1])
        return np.where(y > stage, -np.log(p), np.where(y == stage, -np.log1p(-p), 0.0))


def stage_replay(contexts, issued, available, outcomes, *, strength=50.0):
    """Predict how many successive stages pass. One context matrix per stage.

    Labels are 0 through the number of stages. A pending label may be -1
    with infinite release time. No future outcome determines which rows
    receive forecasts.
    """
    matrices = tuple(contexts)
    if not matrices:
        raise ValueError("no stages")
    y = _outcomes(outcomes, len(issued), len(matrices) + 1, np.isposinf(available))
    columns = []
    for j, x in enumerate(matrices):
        target = np.where(y < j, -1, (y > j).astype(int))
        pred = categorical_replay(x, issued, available, target, classes=2, strength=strength)
        columns.append(pred[:, -1, 1])
    return StageForecast(np.column_stack(columns))
