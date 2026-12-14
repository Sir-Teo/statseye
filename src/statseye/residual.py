"""One-step residual forecasts from delayed numeric observations. Requires the fit extra."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class ResidualBatch:
    """All forecasts made at one instant, indexed by the original input rows."""

    indices: np.ndarray
    released: int
    coefficients: np.ndarray
    forecast: np.ndarray


def residual_replay(
    features,
    issued,
    available,
    baseline,
    target,
    *,
    penalty=10.0,
    max_change=None,
    bounds=None,
    weights=None,
):
    """Yield chronological batches of ridge corrections on frozen inputs.

    Numeric clocks must use the same unit. Use +inf for unavailable feedback.
    Equal issue times share one fit. A past result arriving at issue is
    available. Shift release times forward to impose an embargo. Supply a
    constant column if an intercept is wanted. Weights affect fitting only.
    Corrections learn target minus the original baseline, even when clipped.
    """
    x, base, y = (np.asarray(v, dtype=float) for v in (features, baseline, target))
    cut, ready = map(np.asarray, (issued, available))
    if x.ndim != 2 or x.shape[1] == 0 or not np.isfinite(x).all():
        raise ValueError("expected a finite feature matrix")
    n, k = x.shape
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    if any(v.shape != (n,) for v in (base, y, cut, ready, w)):
        raise ValueError("incompatible rows")
    if cut.dtype.kind not in "iuf" or ready.dtype.kind not in "iuf":
        raise ValueError("expected numeric clocks")
    # Mixed numeric clocks must still preserve every finite integer tick.
    common = np.result_type(cut, ready)
    if common.kind == "f" and any(
        v.dtype.kind in "iu" and ((v > 2**53) | (v < -(2**53))).any() for v in (cut, ready)
    ):
        raise ValueError("clock precision loss")
    if not np.isfinite(cut).all() or not (ready > cut).all():
        raise ValueError("feedback must follow issue")
    if not np.isfinite(y[np.isfinite(ready)]).all() or not np.isfinite(base).all():
        raise ValueError("nonfinite baseline or released observation")
    if not np.isfinite(w).all() or (w < 0).any():
        raise ValueError("invalid weights")
    if not np.isfinite(penalty) or penalty <= 0:
        raise ValueError("positive penalty required")
    if max_change is not None and (not np.isfinite(max_change) or max_change < 0):
        raise ValueError("invalid correction cap")
    if bounds is not None:
        lo, hi = bounds
        if not (
            np.isfinite(lo) and np.isfinite(hi) and lo < hi and ((base >= lo) & (base <= hi)).all()
        ):
            raise ValueError("invalid prediction bounds or baseline")

    order = np.argsort(cut, kind="stable")
    labels = np.argsort(ready, kind="stable")
    releases = ready[labels]
    gram = penalty * np.eye(k)
    rhs = np.zeros(k)
    beta = np.zeros(k)
    start = cursor = 0
    times = cut[order]
    boundaries = np.flatnonzero(times[1:] != times[:-1]) + 1
    for stop in np.append(boundaries, n) if n else ():
        ix = order[start:stop]
        end = int(np.searchsorted(releases, cut[ix[0]], side="right"))
        if end > cursor:
            past = labels[cursor:end]
            rows = x[past]
            weighted = rows.T * w[past]
            gram += weighted @ rows
            rhs += weighted @ (y[past] - base[past])
            beta = np.linalg.solve(gram, rhs)
            if not np.isfinite(beta).all():
                raise ArithmeticError("nonfinite coefficients")
            cursor = end
        change = x[ix] @ beta
        if max_change is not None:
            change = np.clip(change, -max_change, max_change)
        result = base[ix] + change
        if bounds is not None:
            result = np.clip(result, lo, hi)
        if not np.isfinite(result).all():
            raise ArithmeticError("nonfinite forecast")
        yield ResidualBatch(ix, cursor, beta.copy(), result)
        start = stop
