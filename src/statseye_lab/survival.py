"""Monotone threshold probability estimates without third-party dependencies."""

from math import isfinite


def project_survival(thresholds, probabilities):
    """Nearest nonincreasing probabilities under unweighted squared error.

    Use one subject, statistic, decision time and settlement convention.
    Thresholds must increase strictly. The pool-adjacent-violators algorithm
    preserves the sum and takes linear time. For every consistent realized
    outcome, the sum of squared errors cannot increase on this set.
    """
    blocks = []
    previous = None
    for level, p in zip(thresholds, probabilities, strict=True):
        if not isfinite(level) or (previous is not None and level <= previous):
            raise ValueError("expected finite increasing thresholds")
        previous = level
        if not 0 <= p <= 1:
            raise ValueError("expected finite probabilities")
        blocks.append((float(p), 1))
        while len(blocks) > 1:
            left, n = blocks[-2]
            right, m = blocks[-1]
            if left / n >= right / m:
                break
            blocks[-2:] = [(left + right, n + m)]
    return tuple(total / n for total, n in blocks for _ in range(n))
