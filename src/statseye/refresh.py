"""An early price brought up to date by news that came after it.

A price from days before a contest knows almost everything but the news since. A model asked
twice, with the news and without, says what the news is worth. ``refresh`` moves the price by
a share of that, and by a share of how far the model and the price are apart. It works for
two outcomes or for three with a draw between them, in any sport.

    refresh(price, model, before, after, shares=SOCCER)

Every argument is the chances of the outcomes, away to home. Only the gap in strength moves.
How wide a draw is stays the price's.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isclose, isfinite
from statistics import NormalDist

_NORMAL = NormalDist()
_EDGE = 1e-6


@dataclass(frozen=True, slots=True)
class Shares:
    news: float
    """How much of what the model makes of the news the price moves by."""
    gap: float = 0.0
    """How much of the gap between model and price it moves by."""
    lean: float = 0.0
    """How much bolder the price is made first. Prices are often a little too shy."""

    def __post_init__(self):
        if not all(isfinite(v) for v in (self.news, self.gap, self.lean)) or self.lean <= -1:
            raise ValueError("shares are finite, and a lean is above -1")


SOCCER = Shares(news=0.4829883681825609, gap=0.19887634824021513, lean=0.06)
"""Fitted on Germany, England and France 2022-26 for line-ups, with the presets ``soccer`` as
the model and ``soccer-lineups`` before and after them. Scored once on eight other leagues."""

NBA = Shares(news=0.17937598452462683, gap=0.5325227459693334)
"""Fitted on 2024-26 for injury reports with the preset ``nba``. ``before`` has the reports of 20
hours before the start, and ``after`` and the model those of 10 minutes before."""


def _cuts(chances: Sequence[float]) -> list[float]:
    p = [float(v) for v in chances]
    if len(p) not in (2, 3) or not all(isfinite(v) and v >= 0 for v in p) or not isclose(
        sum(p), 1, abs_tol=1e-6
    ):
        raise ValueError("give two or three chances that add up to one, away to home")
    return [_NORMAL.inv_cdf(min(1 - _EDGE, max(_EDGE, sum(p[:i])))) for i in range(1, len(p))]


def edge(chances: Sequence[float]) -> float:
    """The gap in strength that chances stand for, in normal units. Above zero favours home."""
    c = _cuts(chances)
    return -sum(c) / len(c)


def refresh(price: Sequence[float], model: Sequence[float], before: Sequence[float] | None = None,
            after: Sequence[float] | None = None, *, shares: Shares) -> tuple[float, ...]:
    """The price moved by the news. ``before`` and ``after`` are one model without and with it."""
    if (before is None) != (after is None):
        raise ValueError("give the model both without the news and with it, or neither")
    given = [p for p in (model, before, after) if p is not None]
    if any(len(p) != len(price) for p in given):
        raise ValueError("the price and the model speak of different outcomes")
    step = shares.gap * (edge(model) - edge(price))
    if before is not None:
        step += shares.news * (edge(after) - edge(before))
    bold = -shares.lean * edge(price)
    at = [0.0, *(_NORMAL.cdf(c + bold - step) for c in _cuts(price)), 1.0]
    return tuple(b - a for a, b in zip(at, at[1:], strict=False))
