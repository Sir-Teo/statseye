"""Who wins from here: a forecast made before a game, carried on from the score in the middle of it.

    now = from_here(told, lead=1, played=0.5)
    now.home, now.draw, now.away

What is still to come is taken to be like the whole game, only shorter. So the margin to expect of it is
the share that is left of the one told before, and its luck has the same share of the variance. What was
not known of the sides counts for the whole of what is left. Nothing is read from the score about how
good the sides are today, nor is it known who was sent off.

How well this did at half-time in real leagues is in ``research/live``.
"""

from dataclasses import replace
from math import isfinite, sqrt

from .skill import Forecast


def from_here(told: Forecast, lead: float, played: float) -> Forecast:
    """The margin at the end, home less away, where ``lead`` is the margin now and ``played`` the share of
    the game that is over, from 0 to 1. With nothing played and no lead it is the forecast itself."""
    if not (isfinite(lead) and isfinite(played) and 0 <= played <= 1):
        raise ValueError("Give the lead as a number and the share played from 0 to 1")
    left = 1 - played

    def wide(spread: float) -> float:
        doubt = min(told.doubt, spread)
        return max(1e-6, sqrt(left * (spread**2 - doubt**2) + (left * doubt) ** 2))

    parts = {k: v * left for k, v in told.parts.items()} | {"lead": float(lead)}
    return replace(told, mean=lead + told.mean * left, spread=wide(told.spread),
                   close=wide(told.close), doubt=told.doubt * left, parts=parts)  # fmt: skip


__all__ = ["from_here"]
