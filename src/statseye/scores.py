"""What both sides of a game will score, in any sport that keeps score.

    from statseye.adapt import Played
    from statseye.scores import Scored, fit

    past = [Scored(Played(contest, home - away, ready), home + away), ...]
    model = fit(past).model()                    # has learned from every game given
    told = model.forecast(contest)
    told.winner.home, told.total.above(47.5), told.score

Who wins is :func:`statseye.adapt.fit`, as it is. The total is learned by the same filter: each side
pushes it up or down by an amount of its own, and the level of the whole field moves too. Three things
come from the past games of the sport itself: how fast all of that goes, how totals spread around what
was expected, and how much more is scored where the sides are uneven, which the winner's side knows. A place
may push totals up or down too, beside the side that is at home there.

Where past games tell who started (``Contest.people``) and what each did (``Played.did``), what those who
start did before is learned from as well, over both sides together. Numbers known before a game that favour
nobody, such as the wind, go in ``Scored.known`` and in ``forecast(contest, known)``. Those that would have
told past totals clearly better are used.

Give the closing total of past games as ``line`` if you have it. That of a game to come is never read.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import exp
from typing import NamedTuple

import numpy as np

from . import _fast, adapt
from ._rerun import Parts
from .adapt import Played
from .skill import Contest, Forecast, Kind, Settings, Skill, _phi

USUAL, STRAY = (0.17, 0.008, 0.42, 0.93, 0.006, 0.25), (0.7, 1.0, 0.7, 0.12, 1.0, 0.8)
"""What is looked for, as thought at first and how unsure that is in logs: how far apart sides are and how
they drift by the day, the odds that a season is forgotten, the luck of one game, the drift of the whole
field, and how far a closing total is from the truth. In units of how far totals stray. Found on fourteen
histories of eight sports in W659, as is all below."""
UNEVEN = 0.2
"""How unsure it is at first what a gap between the sides adds, the gap squared and in units of a usual one."""
PLACE = 0.1, 0.95
"""How far apart places are in what they add, and how much of that is left a season later. Found in W660."""
SMOOTH, NORMAL, SHY = 0.15, 100, 100
"""How the spread is read off past games: how wide each is smoothed, how many games' worth of a normal is
added, and how many games it takes to believe half of how far closing totals are off on average."""
ROUNDS, WARM, LEAST = 3, 0.2, 20
"""How often each number is looked at, the share of the first games that only teach, and the games it takes."""
GRID = np.linspace(-6, 8, 281)


class Scored(NamedTuple):
    """A game that is over, as for who wins, with what both sides scored together."""

    game: Played
    total: float
    line: float | None = None
    """The closing total."""
    known: Mapping[str, float] = {}
    """Numbers known before the game that favour neither side."""


@dataclass(frozen=True)
class Total(Forecast):
    """One total. Read it by ``mean``, ``above``, ``quantile``, ``range`` and ``crps``. Its chances of who wins
    mean nothing here."""

    shape: tuple[float, ...] = ()
    """The share of past games below each place of a grid, in units of the spread."""

    def above(self, total: float) -> float:
        """The chance that more than this is scored."""
        return 1.0 if total < 0 else float(1 - np.interp((total - self.mean) / self.spread, GRID, self.shape))


class Told(NamedTuple):
    """A game to come."""

    winner: Forecast
    total: Total

    @property
    def score(self) -> tuple[float, float]:
        """What the home and the away side are expected to score."""
        return (self.total.mean + self.winner.mean) / 2, (self.total.mean - self.winner.mean) / 2


@dataclass(frozen=True)
class Sport:
    """What was found of a sport's totals."""

    typical: float
    settings: Settings
    over: float = 0.0
    """By how much totals come out above their closing line on average."""
    shape: tuple[float, ...] = field(default=(), repr=False)
    usual: Mapping[str, float] = field(default_factory=dict)
    """What is usual of each number that was known beforehand. One that is not given is taken to be so."""


def _shape(z: np.ndarray) -> tuple[float, ...]:
    """The share of these below each place of the grid, smoothed and drawn to a normal where they are few."""
    step = GRID[1] - GRID[0]
    at = np.clip((z - GRID[0]) / step, 0, len(GRID) - 1.001)
    low, part = at.astype(int), at % 1
    many = np.bincount(low, 1 - part, len(GRID)) + np.bincount(low + 1, part, len(GRID))  # Each is shared by the two places around it.
    apart = np.array([_phi(k * step / SMOOTH) for k in range(1 - len(GRID), len(GRID))])
    below = apart[np.subtract.outer(np.arange(len(GRID)), np.arange(len(GRID))) + len(GRID) - 1] @ many
    return tuple(((below + NORMAL * np.array([_phi(x) for x in GRID])) / (len(z) + NORMAL)).tolist())


def _turned(game: Contest, gap: float, known: Mapping[str, float], usual: Mapping[str, float], place: bool) -> Contest:
    """The same game, asked for its total: the filter takes the away side off, so its weight is turned."""
    home, away = ({k: w for k, w in side.items() if k.startswith("team:")} for side in (game.home, game.away))
    if place and not game.neutral:
        home |= {"place:" + k[5:]: w for k, w in home.items()}
    facts = {k: float(known[k]) - v for k, v in usual.items() if k in known}
    return Contest(game.event, game.at, game.season, home, {k: -w for k, w in away.items()}, factors={"uneven": gap * gap} | facts, people=game.people)


def _wide(mean, typical: float):
    """How much wider the spread is where more is expected, as counts go."""
    return np.sqrt(np.clip(mean / typical, 0.4, 2.5))


def _settings(x: Sequence[float], scale: float, place: bool) -> Settings:
    sd, drift, lost, noise, level, line = map(exp, x)
    # What is the home edge for a margin is the level of the whole field here. No total is cut short.
    return Settings(scale=scale, noise=noise, line=line, cap=1e6, out=noise, stray=noise, home=0.0, home_sd=0.3, home_drift=level,
                    kinds={"team": Kind(sd, drift, 1 / (1 + lost))} | ({"place": Kind(PLACE[0], carry=PLACE[1])} if place else {}),
                    factors={"uneven": UNEVEN}, together=True)


def _least(lost: Callable, x: np.ndarray, step: np.ndarray) -> np.ndarray:
    """Each number is moved by itself, both ways, by less each time."""
    best = lost(x)
    for _ in range(ROUNDS):
        for i in np.flatnonzero(step):
            for way in (1, -1):
                other = x.copy()
                other[i] += way * step[i]
                if (now := lost(other)) < best - 1e-9:
                    x, best = other, now
                    break
        step = step * 0.6
    return x


@dataclass(frozen=True)
class Found:
    """What :func:`fit` found."""

    winner: adapt.Fitted
    sport: Sport
    games: tuple[Scored, ...] = field(repr=False)

    def model(self) -> "Scores":
        """What has learned from every game given, in the order they were out."""
        model = Scores(self.winner.settings, self.sport)
        for g in sorted(self.games, key=lambda g: (g.game.ready, g.game.contest.event)):
            model.learn(g)
        return model


class Scores:
    """Who wins and how much is scored, from all that is out so far."""

    def __init__(self, winner: Settings, sport: Sport):
        self.winner, self.sport, self.total = Skill(winner), sport, Skill(sport.settings)

    def _asked(self, game: Contest, known: Mapping[str, float]) -> tuple[Forecast, Contest]:
        told = self.winner.forecast(game)
        return told, _turned(game, told.mean / self.winner.settings.scale, known, self.sport.usual, "place" in self.sport.settings.kinds)

    def forecast(self, game: Contest, known: Mapping[str, float] = {}) -> Told:  # noqa: B006
        """A game to come, with what is known of it by now. It learns nothing."""
        winner, game = self._asked(game, known)
        told, sport = self.total.forecast(game), self.sport
        mean = max(told.mean + sport.typical, 0.05 * sport.typical)
        parts = {("level" if k == "home:edge" else k.removeprefix("factor:")): v for k, v in told.parts.items()}
        wide = float(_wide(mean, sport.typical))
        return Told(winner, Total(told.event, mean, told.spread * wide, told.close * wide, told.doubt, 0.0,
                                  {"typical": sport.typical, **parts}, sport.shape))

    def learn(self, done: Scored) -> None:
        """Take in a game that is over."""
        g, sport = done.game, self.sport
        _, turned = self._asked(g.contest, done.known)
        self.total.learn(turned, done.total - sport.typical, None if done.line is None else done.line + sport.over - sport.typical, did=g.did)
        self.winner.learn(g.contest, g.margin, g.line, g.measures, g.did)


def fit(games: Iterable[Scored], *, home: bool = True) -> Found:
    """A sport finds how its games are scored from past ones, in any order. The same games always give the same.

    ``home=False`` is for sports where nobody is at home. Twenty games are enough to begin."""
    games = tuple(sorted(games, key=lambda g: (g.game.contest.at, g.game.contest.event)))
    if len(games) < LEAST:
        raise ValueError(f"give at least {LEAST} games")
    totals = np.array([g.total for g in games], float)
    if not np.isfinite(totals).all() or totals.min() < 0 or not totals.std() > 0:
        raise ValueError("totals are numbers from nothing up, and not all alike")
    winner = adapt.fit([g.game for g in games], home=home)
    typical, scale, skip = float(totals.mean()), float(totals.std()), int(WARM * len(games))
    off = [g.total - g.line for g in games if g.line is not None]
    over = sum(off) / (len(off) + SHY)
    names = sorted({k for g in games for k in g.known})
    if "uneven" in names or not all(np.isfinite(v) for g in games for v in g.known.values()):
        raise ValueError("what was known is told in numbers, and none of them is named uneven")
    usual = {k: float(np.mean([g.known[k] for g in games if k in g.known])) for k in names}
    place = bool(home and PLACE)
    asked = [_turned(g.contest, told.mean / winner.settings.scale, one.known, usual, place)
             for one, (g, told) in zip(games, adapt.replay([g.game for g in games], winner.settings)[0], strict=True)]
    turned = [Played(c, g.total - typical, g.game.ready, None if g.line is None else g.line + over - typical, did=g.game.did)
              for c, g in zip(asked, games, strict=True)]
    quick = Parts(turned, "") if _fast.parts and all(g.ready > g.contest.at for g in turned) else None

    def told(s: Settings) -> tuple[np.ndarray, np.ndarray]:
        """What each total was expected to be, and the spread of that."""
        if quick:
            seen = np.empty((len(games), 2))
            quick.told(s, None, seen)
        else:
            seen = np.array([(f.mean / scale, (f.doubt / scale) ** 2) for _, f in adapt.replay(turned, s)[0]])
        return typical + scale * seen[:, 0], scale * np.sqrt(seen[:, 1] + s.out**2)

    start, stray = np.log(USUAL), np.array(STRAY)
    if not off:
        stray[-1] = 0.0

    def lost(s: Settings) -> float:
        mean, spread = told(s)
        return float((np.log(spread / scale) + ((totals - mean) / spread) ** 2 / 2)[skip:].sum())

    def far(x: np.ndarray) -> float:
        return float((((x - start)[stray > 0] / stray[stray > 0]) ** 2).sum() / 2)

    s = _settings(_least(lambda x: lost(_settings(x, scale, place)) + far(x), start, stray * 0.9), scale, place)
    if any(all(g.game.contest.people) for g in games):
        s = replace(s, did=adapt._did([g.game for g in games], s.kinds["team"].sd))
    if names:
        facts = [g._replace(contest=replace(g.contest, factors={k: v for k, v in g.contest.factors.items() if k in usual})) for g in turned]
        s, _ = adapt._known(s, facts, lost)
        usual = {k: v for k, v in usual.items() if k in s.factors}
    mean, spread = told(s)
    mean = np.maximum(mean, 0.05 * typical)
    z = ((totals - mean) / spread / _wide(mean, typical))[skip:]
    return Found(winner, Sport(typical, s, over, _shape(z), usual), games)
