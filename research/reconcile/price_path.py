"""Separate forecast accuracy within the spread from gain beyond both charges."""

from dataclasses import dataclass

import numpy as np

from statseye.execution import PaperCosts

_DEFAULT = PaperCosts()


@dataclass(frozen=True, slots=True)
class PricePath:
    midpoint: np.ndarray
    quoted: np.ndarray
    charged: np.ndarray
    forecast: np.ndarray
    side: np.ndarray
    debit: np.ndarray

    @property
    def surplus(self):
        return abs(self.forecast - self.charged)

    def attribution(self, payout):
        """Brier improvement at each step. Each row sums to total gain."""
        actual = np.asarray(payout, float)
        if actual.shape != self.midpoint.shape or not ((actual >= 0) & (actual <= 1)).all():
            raise ValueError("expected aligned unit payouts")
        steps = np.column_stack((self.midpoint, self.quoted, self.charged, self.forecast))
        return -np.diff((steps - actual[:, None]) ** 2, axis=1)

    def immediate(self, payout):
        """One unit bought at the initial ask including modeled costs, assuming access."""
        actual = np.asarray(payout, float)
        if actual.shape != self.midpoint.shape or not ((actual >= 0) & (actual <= 1)).all():
            raise ValueError("expected aligned unit payouts")
        return np.where(self.side == 0, actual, 1 - actual) - self.debit


def price_path(asks, forecast, *, costs=_DEFAULT):
    """Clip an aligned forecast first to the two asks and then the fee-adjusted asks.

    Inputs are complementary YES and NO offers. Side 0 buys YES and 1
    buys NO. Only a strictly positive surplus indicates crossing costs.
    The minimum signal hurdle and execution rules are caller decisions.
    """
    a, p = np.asarray(asks, float), np.asarray(forecast, float)
    if (
        a.ndim != 2
        or a.shape[1] != 2
        or not ((a > 0) & (a < 1)).all()
        or (a.sum(1) < 1 - 1e-12).any()
    ):
        raise ValueError("expected two uncrossed asks")
    if p.shape != (len(a),) or not ((p >= 0) & (p <= 1)).all() or not isinstance(costs, PaperCosts):
        raise ValueError("invalid probabilities or costs")
    prices, indices = np.unique(a.ravel(), return_inverse=True)
    debit = np.array([costs.debit(v) for v in prices])[indices].reshape(a.shape)

    def bound(x):
        return np.clip(p, 1 - x[:, 1], x[:, 0])

    midpoint = (1 + a[:, 0] - a[:, 1]) / 2
    side = (p < midpoint).astype(int)
    return PricePath(
        midpoint, bound(a), bound(debit), p.copy(), side, debit[np.arange(len(p)), side]
    )
