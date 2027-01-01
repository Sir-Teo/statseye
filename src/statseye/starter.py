"""Chances in a league with few results: who wins, before there is much to go by.

    model = Starter()
    model.learn_day([played, ...])
    model.forecast(contest).home

With under a hundred results the settings that suit a league cannot be found yet, and a forecast
rests on what leagues are like in general. Two views of that are averaged. One is
:class:`~statseye.league_blend.Blend` with no sport named. The other is the regression below, which
weighs at once how unequal the sides may be, by how well each answer explains the results so far.
Chances of a draw are those of Blend, which starts from what is usual and not from none.

How it was chosen and tested is in ``research/small``. ``weight`` says how much it counts for.
"""

from math import copysign, exp, log, sqrt
from statistics import NormalDist

import numpy as np

from .adapt import Played
from .adaptive import Chances
from .league_blend import Blend
from .skill import Contest

WHOLE, NONE = 60, 100
"""Up to so many results it counts alone, and from so many on not at all."""
GAPS = 0.15, 0.3, 0.5, 0.75, 1.1, 1.6
"""How far sides may lie apart, as standard deviations of strength in units of a usual margin."""
HOME, HOME_DOUBT = 0.1, 0.2
"""What playing at home is worth to begin with, in the same units, and how unsure that is."""
NOISE, NOISE_GAMES = 0.9, 3.0
"""The variance of a margin that strength does not explain, and how many games that is worth."""
_NORMAL = NormalDist()


def weight(results: int) -> float:
    """The share of this forecast, with the rest left to the one that finds its own settings."""
    return min(1.0, max(0.0, (NONE - results) / (NONE - WHOLE)))


class _Gaps:
    """A regression of margins on the two sides, averaged over :data:`GAPS`.

    A margin counts by its square root, so that one rout does not decide what a side is like."""

    def __init__(self):
        self._sides: dict[str, int] = {}
        self._games: list[tuple[int, int, bool, float]] = []
        self._fits: list | None = None

    def learn(self, home: str, away: str, neutral: bool, margin: float) -> None:
        one, two = (self._sides.setdefault(s, len(self._sides)) for s in (home, away))
        self._games.append((one, two, neutral, copysign(sqrt(abs(margin)), margin)))
        self._fits = None

    def _fit(self) -> list[tuple[float, np.ndarray, np.ndarray, float, float]]:
        n, last = len(self._games), len(self._sides)
        x, at = np.zeros((n, last + 1)), np.arange(n)
        home, away, neutral, margin = (np.array(c) for c in zip(*self._games, strict=True))
        x[at, home], x[at, away], x[:, last] = 1, -1, ~neutral.astype(bool)
        y = margin / sqrt(np.mean(margin**2) + 1e-9) - HOME * x[:, last]
        square, cross, found = x.T @ x, x.T @ y, []
        for gap in GAPS:
            sure = np.full(last + 1, gap**-2)
            sure[last] = HOME_DOUBT**-2
            spread = np.linalg.inv(square + np.diag(sure))
            mean, shape = spread @ cross, NOISE_GAMES + n / 2
            left = NOISE_GAMES * NOISE + (y @ y - mean @ cross) / 2
            told = (np.linalg.slogdet(spread)[1] + np.log(sure).sum()) / 2 - shape * log(left)
            mean[last] += HOME
            found.append((told, mean, spread, left / shape, gap))
        best = max(f[0] for f in found)
        share = [exp(f[0] - best) for f in found]
        return [(s / sum(share), *f[1:]) for s, f in zip(share, found, strict=True)]

    def win(self, home: str, away: str, neutral: bool, draw: float) -> float:
        """The chance of the home side if somebody wins, where even sides draw as often as told."""
        if self._fits is None:
            self._fits = self._fit()
        last, strange = len(self._sides), 0
        x = np.zeros(last + 1)
        x[last] = not neutral
        for side, sign in ((home, 1), (away, -1)):
            if side in self._sides:
                x[self._sides[side]] += sign
            else:
                strange += 1  # As strong as anybody, and as unsure as at the start.
        edge, ours, theirs = _NORMAL.inv_cdf(0.5 + draw / 2), 0.0, 0.0
        for share, mean, spread, noise, gap in self._fits:
            by, wide = float(x @ mean), sqrt(noise * (1 + x @ spread @ x + strange * gap**2))
            level = edge * sqrt(noise)
            ours += share * _NORMAL.cdf((by - level) / wide)
            theirs += share * _NORMAL.cdf((-by - level) / wide)
        return ours / (ours + theirs)


class Starter:
    def __init__(self):
        self._blend, self._gaps = Blend(sport="other"), _Gaps()

    @property
    def prior(self) -> int:
        return self._blend.prior

    def learn_day(self, games: list[Played]) -> None:
        """All games of one date at once, so that none is told from another."""
        self._blend.learn_day(games)
        for game in games:
            self._gaps.learn(*_sides(game.contest), game.contest.neutral, game.margin)

    def forecast(self, contest: Contest) -> Chances:
        """Chances for a contest after the last date learned. It needs one result at least."""
        told = self._blend.forecast(contest)
        n, draws = self._blend.prior, self._blend.draws
        usual = (draws + 3) / (n + 12)
        win = self._gaps.win(*_sides(contest), contest.neutral, usual)
        win = (win + told.home / (told.home + told.away)) / 2
        return Chances((1 - told.draw) * win, told.draw, (1 - told.draw) * (1 - win))


def _sides(contest: Contest) -> tuple[str, str]:
    return " / ".join(contest.home), " / ".join(contest.away)


__all__ = ["Starter", "weight"]
