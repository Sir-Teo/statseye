"""What both sides of a game will score, in any sport that keeps score.

    from statseye.adapt import Played
    from statseye.scores import Scored, fit

    past = [Scored(Played(contest, home - away, ready), home + away), ...]
    model = fit(past).model()                    # has learned from every game given
    told = model.forecast(contest)
    told.winner.home, told.total.above(47.5), told.score

Who wins is :func:`statseye.adapt.fit`. Where more is expected to be scored than usual, the gap between the sides
and the luck of a game both grow, as the root of it: so margins are wider there, and fewer games end level. That
holds in most sports, and is left out where past margins speak against it. The total is learned by the same filter: each side
pushes it up or down by an amount of its own, and the level of the whole field moves too. Three things
come from the past games of the sport itself: how fast all of that goes, how totals spread around what
was expected, and how much more is scored where the sides are uneven, which the winner's side knows. A place
may push totals up or down too, beside the side that is at home there.

Where past games tell who started (``Contest.people``) and what each did (``Played.did``), what those who
start did before is learned from as well, over both sides together.

A score is partly luck. Give what else was counted in past games, both sides together, as ``Scored.counted``,
such as ``{"shots": 31, "turnovers": 24}``. What each of these is worth is found, as for who wins, and they
are used where that would have told past totals clearly better, from some 500 past games on. Some sides always
score more than their numbers say, or less. That part is learned as well, side by side, and taken off.

What was not expected of a side's last games comes back a little in its next, and is gone within days. By how
much is found for each sport.

Give the closing total of past games as ``line`` if you have it. That of a game to come is never read.

A score typed wrong by far, such as 8000 for 80, is left out of all that is learned of totals. See ``FAR``.

A question moves the clock of the model on, see :class:`statseye.skill.Skill`: ask in order of time.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import exp, inf, isfinite, lgamma, log, nan
from typing import NamedTuple

import numpy as np

from . import adapt
from ._rerun import Parts
from .adapt import SHARE, Played
from .skill import BEND, DAY, Box, Contest, Forecast, Kind, Settings, Skill, _phi, apiece

USUAL, STRAY = (0.17, 0.008, 0.42, 0.93, 0.006, 0.25), (0.7, 1.0, 0.7, 0.12, 1.0, 0.8)
"""What is looked for, as thought at first and how unsure that is in logs: how far apart sides are and how
they drift by the day, the odds that a season is forgotten, the luck of one game, the drift of the whole
field, and how far a closing total is from the truth. In units of how far totals stray. Found on fourteen
histories of eight sports in W659, as is all below."""
UNEVEN = 0.2
"""How unsure it is at first what a gap between the sides adds, the gap squared and in units of a usual one."""
PLACE = 0.1, 0.95
"""How far apart places are in what they add, and how much of that is left a season later. Found in W660."""
QUIET = (1.0, 0.85, 0.75, 0.6, 0.5, 0.4)
"""For ``Scored.counted``: how noisy what a game shows is with these numbers, beside the total alone, as looked at."""
MANY = 500
"""How many past games it takes before these numbers are looked at. With fewer, their weights are mostly luck. Found in W661."""
STEADY = 30, 0.5
"""How many games it takes to believe half of how far a side's numbers are off its scores on average, and how
much of those games is left a season later. Found in W663."""
ECHO, ECHOES = (0.7, 10.0), (0.02, 0.02)
"""What is left of the surprise of a side's game after its next, and in how many days it fades to a third
besides; then how much of it comes back, as thought at first and how unsure that is. Found in W664."""
GROWS, SHARES = 0.3, (0.1, 0.2, 0.3, 0.7, 0.8, 0.9)
"""Margins go with the root of how much is expected, unless past ones were told worse so by more than this, in
summed log loss of beating the margins that these shares of past games fell below. Found in W667."""
STRAYS = 0.07
"""How unsure it is at first, in logs, whether margins far from level come wider or tighter than who wins tells.
Past margins tell, by the same shares. Found in W670."""
RATIO = True
"""What a margin is of all that was scored goes with it as one more number of the game. In some sports a game
won by as much says more of the sides where less was scored. It is used where that helped. Found in W670."""
SMOOTH, NORMAL, SHY = 0.15, 100, 100
"""How the spread is read off past games: how wide each is smoothed, how many games' worth of what is usual is
added, and how many games it takes to believe half of how far closing totals are off on average."""
LEANS = True
"""Whether what is usual leans to high totals, as counts do, and is not a normal. Found in W668."""
TRUST, PARTS = (*(12.5 * 2**k for k in range(11)), 1e6), 10
"""How many games' worth of what is usual may be added in place of ``NORMAL``, each as likely at first. Past
games tell which, by how evenly they fall in this many parts that are equally likely if it is right. Found in W669."""
FAR, BEYOND = 15.0, (2.0, 100, 1.5)
"""When a total is taken for a slip of the pen. Its root must be over ``FAR`` times as far from the middle one as is
usual, and by chance alone half of all counts stray by a third: so no total of 36 or less is ever one where the middle
one is 1 or more. It must also be over twice the largest other total, or over four times where that is read off 100 games, and
more where there are fewer: the first of ``BEYOND`` times one and the ratio of games to the power given last. And the
margin must be over ``adapt.FREAK`` times the usual one, or the total as many times the middle one. Set on invented
leagues of 19 sports. On new ones 2 clean games were left out in 49 million questions, and none of 39,773 real games
in 16 leagues. On 18 sports it was not set on 311 were in 16 million, most of them ties of 47 goals and more between
sides of an even league and far weaker ones. That did the forecast of totals no harm. One score times 100 is mostly
found, and one times 10 where many points are scored and there are 100 past games. A smaller slip is believed."""
ROUNDS, WARM, LEAST = 3, 0.2, 20
"""How often each number is looked at, the share of the first games that only teach, and the games it takes."""
GRID = np.linspace(-6, 8, 281)


_AT = np.linspace(-9, 9, 18001)
_BELOW = np.array([_phi(x) for x in _AT])


def _off_by(x, mean, spread, close, level):
    """How far a margin lies below the one to expect, in spreads, as ``Forecast.above`` has it, for many at once."""
    far = 1 - np.exp(-np.maximum(0, np.abs(x) - level) / spread)
    most = np.minimum(close, spread) / (1 + (np.abs(mean) + level) / spread)
    return (mean - x) / (close + np.clip(spread - close, -most, most) * far)


def _above(x, mean, spread, close, level):
    """As ``Forecast.above``, for many at once, and read off a table."""
    return np.interp(_off_by(x, mean, spread, close, level), _AT, _BELOW)


class Scored(NamedTuple):
    """A game that is over, as for who wins, with what both sides scored together."""

    game: Played
    total: float
    line: float | None = None
    """The closing total."""
    counted: Mapping[str, float] | None = None
    """What else was counted in the game, both sides together. It is learned from once the game is over."""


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
        """What the home and the away side are expected to score: the pair that sums to the total and is as far apart
        as the margin told. So where a margin is told larger than the total, one side comes out below zero. Read that
        as none. It happens where little is scored and sides are far apart."""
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
    """What is usual of each number of ``Scored.counted`` that is used."""
    steady: tuple[float, float] | None = None
    """As ``STEADY``, where such numbers are used."""
    echo: float = 0.0
    """How much of the surprises of the last games of both sides comes back, in units of the spread."""
    grows: bool = False
    """Whether margins are wider where more is expected."""
    strays: float = 1.0
    """How many times as wide margins far from level are than who wins tells."""
    beyond: tuple[float, float, float] = (inf, inf, inf)
    """What a game must pass to be a slip of the pen: the first in its total, and the second in its margin or the
    third in its total. How much is scored does not learn from it."""


class _Echo:
    """How far the last games of each side came out above what was expected, in units of the spread."""

    def __init__(self):
        self.held = {}

    def _side(self, name: str, at: float, season: str) -> float:
        value, then, when = self.held.get(name, (0.0, at, season))
        return value * exp(-max(0.0, at - then) / DAY / ECHO[1]) if when == season else 0.0

    def of(self, game: Contest) -> float:
        return sum(self._side(k, game.at, game.season) for side in (game.home, game.away) for k in side if k.startswith("team:"))

    def learn(self, game: Contest, z: float) -> None:
        for side in (game.home, game.away):
            for k in side:
                if k.startswith("team:"):
                    self.held[k] = ECHO[0] * self._side(k, game.at, game.season) + z, game.at, game.season


def _echoes(games: Sequence[Played], z: np.ndarray) -> np.ndarray:
    """What :class:`_Echo` says before each game, from the results that were out by then."""
    echo, out, done, first = _Echo(), np.empty(len(games)), sorted(range(len(games)), key=lambda i: (games[i].ready, games[i].contest.event)), 0
    for i, g in enumerate(games):
        while first < len(done) and games[done[first]].ready <= g.contest.at:
            echo.learn(games[done[first]].contest, z[done[first]])
            first += 1
        out[i] = echo.of(g.contest)
    return out


class _Gaps:
    """How far the numbers of each side's games are off what was scored in them, on average so far."""

    def __init__(self, settings: Settings, steady: tuple[float, float] | None):
        self.settings, self.steady, self.held = settings, steady, {}

    def take(self, game: Contest, total: float, counted: Mapping[str, float] | None) -> float:
        """The total to learn from, so that what is steady in the numbers of these sides is left out. Then this game counts too."""
        s = self.settings
        if not (self.steady and s.box and s.box.margin) or not all(isfinite((counted or {}).get(k, nan)) for k in s.box.worth):
            return total
        (many, left), off, sides = self.steady, 0.0, [*game.home, *game.away]
        sides = [k for k in sides if k.startswith("team:")]
        for k in sides:
            n, gap, season = self.held.get(k, (0.0, 0.0, game.season))
            if season != game.season:
                n, gap = left * n, gap * left * (n + many) / (left * n + many)
            self.held[k] = n, gap, game.season
            off += gap
        new = s.shown(total, counted)[0] - total / s.scale - off
        for k in sides:
            n, gap, season = self.held[k]
            self.held[k] = n + 1, gap + new / (n + 1 + many), season
        return total - off * s.scale / s.box.margin


def _leaned(wide: float) -> np.ndarray:
    """The share below each place of the grid where points come one by one: a gamma that leans as such counts do.

    ``wide`` is the spread in units of the mean, and that is how far it leans."""
    k = 4 / min(wide, 1.5) ** 2
    fine = np.linspace(GRID[0], GRID[-1], 50 * (len(GRID) - 1) + 1)
    x = np.maximum(k + (fine[1:] + fine[:-1]) / 2 * np.sqrt(k), 1e-12)
    mass = np.exp((k - 1) * np.log(x / k) - x + k)
    return (np.concatenate([[0.0], np.cumsum(mass)]) / mass.sum())[::50]


def _trusted(z: np.ndarray, half: np.ndarray, usual: np.ndarray) -> float:
    """How far to go by what is usual, from none to one: the share of it among ``TRUST``, by how likely each makes these.

    A whole number stands for all that rounds to it, ``half`` to each side, so it may fall in many parts."""
    low, high = (np.interp(z + way * half, GRID, usual) for way in (-1, 1))
    below = [np.clip((k / PARTS - low) / np.maximum(high - low, 1e-9), 0, 1).sum() for k in range(1, PARTS)]
    many = np.diff([0.0, *below, len(z)])
    odds = np.array([lgamma(n) - lgamma(n + len(z)) + sum(lgamma(m + n / PARTS) - lgamma(n / PARTS) for m in many) for n in TRUST])
    odds = np.exp(odds - odds.max())
    return float((odds * [n / (n + len(z)) for n in TRUST]).sum() / odds.sum())


def _shape(z: np.ndarray, wide: float | None = None, half: np.ndarray | None = None) -> tuple[float, ...]:
    """The share of these below each place of the grid, smoothed and drawn to what is usual of counts as far as they bear it out."""
    step = GRID[1] - GRID[0]
    at = np.clip((z - GRID[0]) / step, 0, len(GRID) - 1.001)
    low, part = at.astype(int), at % 1
    many = np.bincount(low, 1 - part, len(GRID)) + np.bincount(low + 1, part, len(GRID))  # Each is shared by the two places around it.
    apart = np.array([_phi(k * step / SMOOTH) for k in range(1 - len(GRID), len(GRID))])
    below = apart[np.subtract.outer(np.arange(len(GRID)), np.arange(len(GRID))) + len(GRID) - 1] @ many
    usual = _leaned(wide) if LEANS and wide else np.array([_phi(x) for x in GRID])
    trust = _trusted(z, half, usual) if TRUST and half is not None else NORMAL / (len(z) + NORMAL)
    return tuple(((1 - trust) * below / len(z) + trust * usual).tolist())


def _turned(game: Contest, gap: float, place: bool) -> Contest:
    """The same game, asked for its total: the filter takes the away side off, so its weight is turned."""
    home, away = ({k: w for k, w in side.items() if k.startswith("team:")} for side in (game.home, game.away))
    if place and not game.neutral:
        home |= {"place:" + k[5:]: w for k, w in home.items()}
    return Contest(game.event, game.at, game.season, home, {k: -w for k, w in away.items()}, factors={"uneven": gap * gap}, people=game.people)


def _with_share(done: Scored) -> Played:
    """The game with what its margin is of all that was scored."""
    g = done.game
    return g._replace(measures={**(g.measures or {}), SHARE: float(g.margin) / float(done.total) if done.total else 0.0}) if RATIO else g


def _slip(total, margin, beyond: tuple[float, float, float]):
    """Whether a game passes these, for one or for many at once."""
    far, wide, much = beyond
    return (total > far) & ((abs(margin) > wide) | (total > much))


def _beyond(totals: np.ndarray, margins: np.ndarray) -> tuple[float, float, float]:
    """What a game must pass to be a slip of the pen, see ``FAR``."""
    middle, wide = float(np.median(totals)), adapt.FREAK * float(np.median(np.abs(margins[margins != 0])))
    off, much = np.abs(np.sqrt(totals) - np.sqrt(middle)), adapt.FREAK * middle
    # A middle of 1.5 is next to most totals of a low sport, and they would seem to stray by less than chance has it.
    far, more = float((np.sqrt(middle) + FAR * max(1 / 3, np.median(off[off > 0]))) ** 2), BEYOND[0] * (1 + (BEYOND[1] / len(totals)) ** BEYOND[2])
    odd = _slip(totals, margins, (far, wide, much))
    top = float(totals[~odd].max())
    for x in np.sort(totals[odd]).tolist():  # The largest that is not alone up there is a true one.
        if x > more * top:
            break
        top = x
    return max(far, more * top), wide, much


def _off(counted: Mapping[str, float] | None, usual: Mapping[str, float]) -> dict[str, float]:
    """How far from usual the numbers of a game are."""
    return {k: float(v) - usual[k] for k, v in (counted or {}).items() if k in usual}


def _boxed(s: Settings, games: Sequence[Played], skip: int, told: Callable, lost: Callable, steady: Callable) -> Settings:
    """The settings with what the other numbers of a game are worth, if they clearly help."""
    names, table, size = adapt._counted(games)
    full = np.isfinite(table).all(1)
    full[:skip] = False
    if not names or full.sum() < adapt.SEEN:
        return s
    also = BEND * np.tanh(table[full] / size / BEND)
    try:
        w = adapt._weighed(np.column_stack([np.array([g.margin for g in games])[full] / s.scale, also]), told(s)[full], 1.0)
    except ValueError:
        return s
    box = Box(float(w[0]), {n: (float(v), float(u)) for n, v, u in zip(names, w[1:], size, strict=True)}, s.noise)
    before = lost(s)
    steady(replace(s, box=box))
    best = min((replace(s, noise=x * s.noise, box=box) for x in QUIET), key=lost)
    return best if before - lost(best) > adapt.CLEAR else s


def _wide(mean, typical: float):
    """How much wider the spread is where more is expected, as counts go."""
    return np.sqrt(np.clip(mean / typical, 0.4, 2.5))


def _grown(told: Forecast, by: float) -> Forecast:
    """The same margin with the gap and the luck this many times as large."""
    return replace(told, mean=told.mean * by, spread=told.spread * by, close=told.close * by, doubt=told.doubt * by,
                   parts={k: v * by for k, v in told.parts.items()})


def _grows(told: np.ndarray, margins: np.ndarray, by: np.ndarray) -> bool:
    """Whether past margins let it be. ``told`` has a row each as in ``Parts.forecasts``."""
    lost = [0.0, 0.0]
    for x in np.floor(np.quantile(margins, SHARES)) + 0.5:
        for i, more in enumerate((1.0, by)):
            mean, spread, close, _, level = told
            chance = np.clip([_phi(z) for z in _off_by(x, mean * more, spread * more, close * more, level).tolist()], 1e-6, 1 - 1e-6)
            lost[i] -= float(np.log(np.where(margins > x, chance, 1 - chance)).sum()) / len(SHARES)
    return lost[1] - lost[0] < GROWS


def _strays(told: np.ndarray, margins: np.ndarray) -> float:
    """How wide past margins far from level came. Who wins is told as before."""
    mean, spread, close, _, level = told
    bars, tries = np.floor(np.quantile(margins, SHARES)) + 0.5, np.exp(np.linspace(-0.5, 0.5, 41))

    def lost(by: float) -> float:
        chance = np.clip([_above(x, mean, by * spread, close, level) for x in bars], 1e-6, 1 - 1e-6)
        return -float(np.log(np.where(margins > bars[:, None], chance, 1 - chance)).sum()) / len(bars) + (log(by) / STRAYS) ** 2 / 2

    return float(min(tries, key=lost))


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
        self.gaps, self.echo = _Gaps(sport.settings, sport.steady), _Echo()

    def _asked(self, game: Contest) -> tuple[Forecast, Contest]:
        told = self.winner.forecast(game)
        return told, _turned(apiece(game) if self.winner.settings.each else game, told.mean / self.winner.settings.scale, "place" in self.sport.settings.kinds)

    def _plain(self, game: Contest) -> tuple[Forecast, float, float]:
        """The total before what comes back of the last games, its mean, and how much wider its spread is there."""
        told, typical = self.total.forecast(game), self.sport.typical
        mean = max(told.mean + typical, 0.05 * typical)
        return told, mean, float(_wide(mean, typical))

    def forecast(self, game: Contest) -> Told:
        """A game to come. It learns nothing, but moves the clock on, as :meth:`statseye.skill.Skill.forecast` does."""
        winner, game = self._asked(game)
        (told, mean, wide), sport = self._plain(game), self.sport
        parts = {("level" if k == "home:edge" else k.removeprefix("factor:")): v for k, v in told.parts.items()}
        if sport.echo:
            parts["echo"] = sport.echo * self.echo.of(game) * told.spread * wide
            mean = max(mean + parts["echo"], 0.05 * sport.typical)
        if (short := mean - sport.typical - sum(parts.values())) > 1e-9 * sport.typical:
            parts["floor"] = short  # No total is told below a twentieth of the typical one.
        if sport.grows:
            winner = _grown(winner, float(_wide(mean, sport.typical)))
        if sport.strays != 1:
            winner = replace(winner, spread=winner.spread * sport.strays)
        return Told(winner, Total(told.event, mean, told.spread * wide, told.close * wide, told.doubt, 0.0,
                                  {"typical": sport.typical, **parts}, sport.shape))

    def learn(self, done: Scored) -> None:
        """Take in a game that is over. A total that is a slip of the pen tells of who wins only, see ``FAR``."""
        g, sport, total = _with_share(done), self.sport, float(done.total)
        _, turned = self._asked(g.contest)
        if not (isfinite(total) and _slip(total, float(g.margin), sport.beyond)):
            if sport.echo:
                told, mean, wide = self._plain(turned)
                self.echo.learn(turned, (total - mean) / (told.spread * wide))
            counted = _off(done.counted, sport.usual)
            self.total.learn(turned, self.gaps.take(turned, total - sport.typical, counted),
                             None if done.line is None else float(done.line) + sport.over - sport.typical, counted, g.did)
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
    played = [_with_share(g) for g in games]
    winner = adapt.fit(played, home=home)
    # What was told of who wins, a row each as in ``Parts.forecasts``.
    if (quick := Parts(played, "")).can(winner.settings):
        first = quick.forecasts(winner.settings)
    else:
        first = np.array([(f.mean, f.spread, f.close, f.doubt, f.level) for _, f in adapt.replay(played, winner.settings)[0]]).T
    everything, apart = games, np.array([g.game.margin for g in games], float)
    if (slips := _slip(totals, apart, beyond := _beyond(totals, apart))).any():
        # From here on it is about how much is scored, and such a game tells nothing of that.
        games = [g for g, slip in zip(games, slips, strict=True) if not slip]
        first, totals = first[:, ~slips], totals[~slips]
    typical, scale, skip = float(totals.mean()), float(totals.std()), int(WARM * len(games))
    off = [float(g.total) - float(g.line) for g in games if g.line is not None]
    over = sum(off) / (len(off) + SHY)
    usual = {k: float(np.mean(x)) for k in sorted({k for g in games for k in g.counted or ()})
             if (x := [v for g in games if (v := (g.counted or {}).get(k)) is not None and np.isfinite(v)])}
    place = bool(home and PLACE)
    asked = [_turned(apiece(g.game.contest) if winner.settings.each else g.game.contest, mean / winner.settings.scale, place)
             for g, mean in zip(games, first[0].tolist(), strict=True)]
    turned = [Played(c, float(g.total) - typical, g.game.ready, None if g.line is None else float(g.line) + over - typical, _off(g.counted, usual), g.game.did)
              for c, g in zip(asked, games, strict=True)]
    quick = Parts(turned, "")

    def steady(s: Settings) -> None:
        """From here on, what is steady in the numbers of a side is left out of what its games show."""
        nonlocal turned, quick
        gaps, now = _Gaps(s, STEADY), np.empty(len(turned))
        for i in sorted(range(len(turned)), key=lambda i: (turned[i].ready, turned[i].contest.event)):
            now[i] = gaps.take(turned[i].contest, turned[i].margin, turned[i].measures)
        turned, quick = [g._replace(margin=float(x)) for g, x in zip(turned, now, strict=True)], quick.moved(now)

    def told(s: Settings) -> tuple[np.ndarray, np.ndarray]:
        """What each total was expected to be, and the spread of that."""
        seen = np.empty((len(games), 4))
        quick.told(s, None, seen)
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
    if usual and len(games) >= MANY:
        bare = turned, quick
        s = _boxed(s, turned, skip, lambda s: (told(s)[0] - typical) / scale, lost, steady)
        if not s.box:
            turned, quick = bare
    mean, spread = told(s)
    mean = np.maximum(mean, 0.05 * typical)
    z, echo = (totals - mean) / spread / _wide(mean, typical), 0.0
    if ECHOES:
        before, (thought, unsure) = _echoes(turned, z), ECHOES
        echo = float(((before * z)[skip:].sum() + thought / unsure**2) / ((before**2)[skip:].sum() + 1 / unsure**2))
        z, mean = z - echo * before, np.maximum(mean + echo * before * spread * _wide(mean, typical), 0.05 * typical)
    luck = (spread * _wide(mean, typical))[skip:]
    lean = float((luck / mean[skip:]).mean())
    margins, wide = np.array([g.game.margin for g in games[skip:]], float), _wide(mean, typical)[skip:]
    first = first[:, skip:]
    grows = GROWS is not None and _grows(first, margins, wide)
    strays = _strays(first * np.array([wide] * 4 + [np.ones(len(wide))]) if grows else first, margins) if STRAYS else 1.0
    return Found(winner, Sport(typical, s, over, _shape(z[skip:], lean, 0.5 / luck), {k: v for k, v in usual.items() if s.box and k in s.box.worth},
                               STEADY if s.box else None, echo, grows, strays, beyond), everything)
