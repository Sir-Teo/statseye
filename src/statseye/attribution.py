"""Account separately for probability accuracy and simulated execution (fit extra)."""

from dataclasses import dataclass

import numpy as np


def _columns(*values):
    arrays = tuple(np.asarray(v, dtype=float) for v in values)
    if any(
        a.shape != arrays[0].shape or not np.isfinite(a).all() or ((a < 0) | (a > 1)).any()
        for a in arrays
    ):
        raise ValueError("expected aligned finite values between zero and one")
    return arrays


@dataclass(frozen=True, slots=True)
class ScoreTerms:
    """Positive gain means lower squared prediction error."""

    alignment: np.ndarray
    penalty: np.ndarray

    @property
    def gain(self):
        return self.alignment - self.penalty


def score_terms(reference, forecast, actual):
    """Decompose squared-error improvement over a reference, per observation.

    Actual can be binary, a fractional settlement, or a later probability.
    Sum or average both components over exactly the same observations.
    """
    q, p, y = _columns(reference, forecast, actual)
    delta = p - q
    return ScoreTerms(2 * delta * (y - q), delta**2)


@dataclass(frozen=True, slots=True)
class ExecutionTerms:
    """Per-unit amounts for matched orders, in fractions of a full payout."""

    outcome: np.ndarray
    spread: np.ndarray
    improvement: np.ndarray
    fee: np.ndarray

    @property
    def net(self):
        return self.outcome - self.spread + self.improvement - self.fee


def execution_terms(midpoint, payout, yes, limit, price, fee):
    """Attribute one or many matched limit orders. Side must be Boolean.

    Midpoint and payout refer to YES. Limit, price and fee apply to the
    chosen side. Limit is the initial displayed ask. Match eligibility,
    identity, and release timing must have been checked by the caller.
    """
    q, y, ask, paid, cost = _columns(midpoint, payout, limit, price, fee)
    side = np.asarray(yes)
    if side.dtype != np.bool_ or side.shape != q.shape:
        raise ValueError("expected one Boolean side per observation")
    fair = np.where(side, q, 1 - q)
    if ((paid <= 0) | (ask >= 1) | (paid > ask + 1e-9) | (ask < fair - 1e-9)).any():
        raise ValueError("invalid initial ask or matched price")
    return ExecutionTerms(np.where(side, y, 1 - y) - fair, ask - fair, ask - paid, cost)
