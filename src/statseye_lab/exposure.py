"""Link discrete workload and production, preserving separate forecasts."""

import numpy as np

from statseye.remainder import _mass, _observed


def _distributions(workload, production):
    a, b = _mass(workload), _mass(production)
    if len(a) != len(b):
        raise ValueError("unaligned forecasts")
    return a / a.sum(1, keepdims=True), b / b.sum(1, keepdims=True)


class ExposureBridge:
    """Discrete coupling of remaining exposure with final production.

    Each row describes one athlete or team. Workload bins are consecutive
    integers starting at zero. Production bins include the count already
    observed. 'unit' is the number of count units per effective event.
    The fit preserves the two input forecasts up to numerical tolerance.
    The tensor costs O(batch * workloads * counts) memory. Batch long panels.
    """

    def __init__(
        self,
        workload,
        production,
        observed,
        *,
        unit=1.0,
        padding=0.5,
        strength=1.0,
        independent=0.02,
    ):
        a, b = _distributions(workload, production)
        if not len(a):
            raise ValueError("empty exposure batch")
        n, size = b.shape
        seen = _observed(observed, n, size)
        if (
            not all(
                np.ndim(v) == 0 and np.isfinite(v) for v in (unit, padding, strength, independent)
            )
            or unit <= 0
            or padding <= 0
            or not 0 <= strength <= 1
            or not 0 <= independent <= 1
        ):
            raise ValueError("invalid exposure parameters")
        grid = np.arange(a.shape[1])
        t = np.log(grid + padding) - np.log((a @ grid)[:, None] + padding)
        count = np.maximum(np.arange(size) - seen[:, None], 0)
        u = (count - (b * count).sum(1, keepdims=True)) / unit
        kernel = np.exp(strength * t.clip(-3, 3)[:, :, None] * u.clip(-10, 10)[:, None, :])
        # Each batch item shares the two scaling vectors across all scenarios.
        scale = b
        for _iteration in range(1, 1001):
            row = (kernel @ scale[:, :, None])[:, :, 0]
            col = (kernel.transpose(0, 2, 1) @ (a / row)[:, :, None])[:, :, 0]
            if np.max(abs(col * scale - b)) < 1e-12:
                break
            scale = b / col
        else:
            raise ArithmeticError("workload coupling failed to converge")
        conditional = kernel * scale[:, None, :] / row[:, :, None]
        conditional = (1 - independent) * conditional + independent * b[:, None, :]
        if not np.allclose((a[:, None, :] @ conditional)[:, 0], b, atol=2e-11, rtol=0):
            raise ArithmeticError("failed to preserve production")
        self.workload = a
        self.production = b
        self.conditional = conditional
        self.iterations = _iteration
        for array in (self.workload, self.production, self.conditional):
            array.setflags(write=False)

    def given(self, amounts):
        """Production law conditional on a particular workload bin in each row."""
        rows = np.arange(len(self.workload))
        amount = _observed(amounts, len(rows), self.workload.shape[1])
        if np.any(self.workload[rows, amount] == 0):
            raise ValueError("unsupported workload")
        return self.conditional[rows, amount]

    def change(self, workload):
        """Retain conditional performance and replace the workload distribution."""
        q = _mass(workload)
        if q.shape != self.workload.shape or np.any((q > 0) & (self.workload == 0)):
            raise ValueError("replacement outside original support")
        return (q[:, None, :] @ self.conditional)[:, 0, :]

    def at_most(self, limits):
        """Condition on workload at or below each threshold. This is not censoring."""
        a = self.workload
        bound = _observed(limits, len(a), a.shape[1])
        q = a * (np.arange(a.shape[1]) <= bound[:, None])
        z = q.sum(1, keepdims=True)
        if np.any(z == 0):
            raise ValueError("impossible workload limit")
        return self.change(q / z)


def tilt_workloads(workload, total):
    """Minimum-relative-entropy adjustment to a sum of expected workloads.

    Input rows form one team. Change only the distribution over each
    member's existing support. This constrains the expectation of the
    aggregate, not each simulated draw.
    """
    a = _mass(workload)
    if not len(a) or np.ndim(total) != 0 or not np.isfinite(total):
        raise ValueError("invalid workload target")
    a = a / a.sum(1, keepdims=True)
    grid = np.arange(a.shape[1])
    low = np.argmax(a > 0, axis=1)
    high = len(grid) - 1 - np.argmax(a[:, ::-1] > 0, axis=1)
    if total < low.sum() or total > high.sum():
        raise ValueError("unattainable workload target")
    for edge in (low, high):
        if total == edge.sum():
            return (grid == edge[:, None]).astype(float)
    log = np.full_like(a, -np.inf)
    np.log(a, out=log, where=a > 0)
    left, right = -1024.0, 1024.0
    slope = 0.0
    for _ in range(80):
        v = log + slope * grid
        q = np.exp(v - v.max(1, keepdims=True))
        q /= q.sum(1, keepdims=True)
        mean = q @ grid
        err = mean.sum() - total
        if abs(err) < 1e-10:
            return q
        if err > 0:
            right = slope
        else:
            left = slope
        var = (q @ (grid**2) - mean**2).sum()
        candidate = slope - err / var if var > 1e-12 else left
        slope = candidate if left < candidate < right else (left + right) / 2
    raise ArithmeticError("workload target failed to converge")
