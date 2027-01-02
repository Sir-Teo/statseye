"""Who wins from here: a forecast made before a game, carried on from the score in the middle of it.

    home, draw, away = chances(told, lead=1, played=0.5)

What is still to come is taken to be like the whole game, only shorter. So the margin to expect of it is
the share that is left of the one told before, and its luck has the same share of the variance. What was
not known of the sides counts for the whole of what is left. Nothing is read from the score about how
good the sides are today, nor is it known who was sent off.

A smooth curve for what is left is wrong near the end of a game with few goals: most likely none comes, and
then one. So :func:`chances` counts the goals one by one where margins are small, and gives somewhat more
room to what is left everywhere, as more happens late than early. :func:`from_here` is the plain version.

How well both did at half-time and at other times in real leagues is in ``research/live``.
"""

from dataclasses import replace
from math import isfinite, lgamma, log, sqrt

import numpy as np

from .skill import Forecast

FEW = 4.0
"""Margins that spread no more than this are counted in goals."""
ROOM = {"goals": 0.9, "points": 0.7}
"""The share of the luck that is left is the share of the game that is left to this power. Both were chosen
on the develop half of ``research/live/wider.md``."""
SETTLED = 1 / 6
"""The share of the game by which goals are counted in full. Before, it goes over from the forecast itself."""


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


def _goals(told: Forecast, lead: int, left: float) -> tuple[float, float, float]:
    """Each side's goals to come are as many as chance makes them around a mean."""
    mean = told.mean * left
    wide = max(told.close**2 * left ** ROOM["goals"], abs(mean) + 1e-3)
    n = np.arange(41)
    gone = np.array([lgamma(k + 1) for k in n])
    one, two = (np.exp(n * log(rate) - rate - gone) for rate in ((wide + mean) / 2, (wide - mean) / 2))
    by = np.convolve(one, two[::-1])  # The chance of each margin from -40 to 40 in what is left.
    at = lead + np.arange(-40, 41)
    home, draw, away = (float(by[x].sum()) for x in (at > 0, at == 0, at < 0))
    total = home + draw + away
    return home / total, draw / total, away / total


def chances(told: Forecast, lead: float, played: float) -> tuple[float, float, float]:
    """How likely it is that the home side wins, that it ends level and that the away side wins."""
    plain = from_here(told, lead, played)  # It looks at what was given too.
    left = 1 - played
    if not left:
        return plain.home, plain.draw, plain.away

    def wide(spread: float) -> float:
        doubt = min(told.doubt, spread)
        return max(1e-6, sqrt(left ** ROOM["points"] * (spread**2 - doubt**2) + (left * doubt) ** 2))

    now = replace(plain, spread=wide(told.spread), close=wide(told.close))
    smooth = now.home, now.draw, now.away
    if not told.level or told.spread > FEW or lead != int(lead) or abs(lead) > 40:
        return smooth
    share = min(1.0, played / SETTLED)
    return tuple(share * g + (1 - share) * s for g, s in zip(_goals(told, int(lead), left), smooth, strict=True))


__all__ = ["chances", "from_here"]
