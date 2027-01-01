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

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import copysign, exp, log, sqrt
from statistics import NormalDist

import numpy as np

from . import any_sport
from .adapt import Played
from .adaptive import Chances
from .league_blend import Blend
from .skill import Contest, Forecast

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
            self._gaps.learn(*any_sport.names(game.contest), game.contest.neutral, game.margin)

    def forecast(self, contest: Contest) -> Chances:
        """Chances for a contest after the last date learned. It needs one result at least."""
        told = self._blend.forecast(contest)
        n, draws = self._blend.prior, self._blend.draws
        usual = (draws + 3) / (n + 12)
        win = self._gaps.win(*any_sport.names(contest), contest.neutral, usual)
        win = (win + told.home / (told.home + told.away)) / 2
        return Chances((1 - told.draw) * win, told.draw, (1 - told.draw) * (1 - win))


def _day(at: float) -> datetime:
    return datetime.fromtimestamp(at, UTC).replace(hour=0, minute=0, second=0, microsecond=0)


PART = "usual of a new league"
"""What :func:`moved` adds to the parts of a margin."""


def moved(told: Forecast, chances: Chances) -> Forecast:
    """The margin told, moved so that exactly these chances are read off it.

    Its spread stays. At the edges of a level game the spread is ``close``, so the margin to expect and
    the width of a level game follow from the two chances of a win."""
    home, away = (_NORMAL.inv_cdf(min(1 - 1e-9, max(1e-9, p))) for p in (chances.home, chances.away))
    mean = told.close * (home - away) / 2
    level = max(0.0, -told.close * (home + away) / 2) if chances.draw else 0.0
    return replace(told, mean=mean, level=level, parts={**told.parts, PART: mean - told.mean})


def never_level(p: Chances) -> Chances:
    """These chances where somebody always wins."""
    return Chances(p.home / (p.home + p.away), 0.0, p.away / (p.home + p.away))


class Early:
    """The forecasts of a model in a league with few results, settled by :class:`Starter`."""

    def __init__(self, past: list[Played], model, decided: bool = False):
        self.model, self.decided, self._starter, days = model, decided, Starter(), defaultdict(list)
        for g in past:
            days[_day(g.contest.at)].append(g)
        for day, games in sorted(days.items()):
            ready = (day + timedelta(days=1)).timestamp()
            self._starter.learn_day([
                g._replace(contest=replace(_plain(g.contest, day), event=f"{day:%Y-%m-%d}-{i:09d}"), ready=ready)
                for i, g in enumerate(sorted(games, key=_order))])  # fmt: skip
        self._next = max(days) + timedelta(days=1)

    def settle(self, contest: Contest, told: Forecast) -> Forecast:
        """What the model told of this contest, by the chances that are best with so few results."""
        if len(set(any_sport.names(contest))) < 2:
            return told  # Two games of one name are a slip, which the page warns of.
        ours = self._starter.forecast(_plain(contest, max(self._next, _day(contest.at))))
        share, theirs = weight(self._starter.prior), (told.home, told.draw, told.away)
        both = (share * a + (1 - share) * b for a, b in zip(ours, theirs, strict=True))
        both = Chances(*both)
        return moved(told, never_level(both) if self.decided else both)

    def forecast(self, contest: Contest):
        told = self.model.forecast(contest)
        if isinstance(told, Forecast):
            return self.settle(contest, told)
        return told._replace(winner=self.settle(contest, told.winner))


def _order(g: Played) -> tuple:
    """As :func:`statseye.any_sport.day_order`, by what is known before a game and never by its score."""
    c = g.contest
    return *any_sport.names(c), c.season, c.neutral, c.at, c.event


def _plain(contest: Contest, day: datetime) -> Contest:
    """It on the first moment of its day, as no result of a day is known before that day is over."""
    return replace(contest, at=day.timestamp())


def suits(past: Iterable[Played], found) -> bool:
    """Whether these results are few, and tell of nothing but who met whom and how it ended.

    Where a file tells more, such as what was known beforehand, or has other competitions to learn from,
    the usual model goes by that and is left alone. Starter was not tested there."""
    past = list(past)
    return len(past) < NONE and not found.settings.each and all(
        len(g.contest.home) == len(g.contest.away) == 1 and g.contest.where == past[0].contest.where
        and not (g.contest.factors or g.contest.on or g.contest.long or g.measures or g.did)
        and g.contest.home.keys() != g.contest.away.keys() and g.line is None for g in past)  # fmt: skip


def early(past: Iterable[Played], found, model, decided: bool = False):
    """The model itself, or with few results one whose chances Starter settles.

    ``decided`` says that no game can end level, see :func:`statseye.any_sport.decided`."""
    past = list(past)
    return Early(past, model, decided) if suits(past, found) else model


def settler(past: Iterable[Played], found, decided: bool = False):
    """The same for :func:`statseye.table.play_out`, or None where the usual model is left alone."""
    past = list(past)
    return Early(past, None, decided).settle if suits(past, found) else None


__all__ = ["Early", "Starter", "early", "moved", "never_level", "settler", "suits", "weight"]
