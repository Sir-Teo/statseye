"""How likely each exact score of a game is, in any sport where both sides count points.

    from statseye.exact import learn
    from statseye.scores import fit

    found = fit(past)
    model, lands = found.model(), learn(found)
    score = lands.of(model.forecast(contest))
    score.most(3)                                            # the likeliest scores, home first
    score.chance(lambda home, away: (home > 0) & (away > 0))  # anything that can be asked of a score

:mod:`statseye.scores` tells how much is scored and by how much a side wins. Here the two become one table of
every score. The total is kept as told. The margin is taken given the total: points that come one by one make
the gap grow with how many came, and the luck with the root of it. Who wins keeps the chances it had.

Scores do not land evenly. Touchdowns make 7 and 10 common and 5 rare, extra time makes a win by one common,
and some pairs, such as 1-1, come oftener than each side alone would say. So past games are counted three
ways: by what a side scored, by how much the game was won, and by the pair. Each count is set against what was
told, and believed as far as such counts stray from what was told by more than luck does. Where they do not,
nothing is changed. Before that, past games tell how far each side scores by itself, one point at a time, as
in football or ice hockey: the table is drawn that far to it. No number is tuned. Found in W668 and W669.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from math import lgamma

import numpy as np

from .scores import GRID, WARM, Found, Scores, Told
from .skill import _phi

SURE = 2.0
"""How many standard errors counts must stray by more than luck before they are believed."""
SWEEPS = 2
"""How often the three ways of counting are gone through."""
MOST = 20_000_000
"""How many chances are worked out at most. Where scores are high, only the last games are then counted."""
LEAST = 1e-12
TIES, ALONE = False, True
"""Whether a margin of none is as wide within a total as it is told without one, as before W669, and whether
the table may be drawn to sides that each score by themselves."""
_AT = np.linspace(-9, 9, 18001)
_BELOW = np.array([_phi(x) for x in _AT])


def _above(x, mean, spread, close, level):
    """As ``Forecast.above``, for many at once."""
    far = 1 - np.exp(-np.maximum(0, np.abs(x) - level) / spread)
    most = np.minimum(close, spread) / (1 + (np.abs(mean) + level) / spread)
    return np.interp((mean - x) / (close + np.clip(spread - close, -most, most) * far), _AT, _BELOW)


def _row(told: Told) -> tuple[float, ...]:
    w, t = told
    return w.mean, w.spread, w.close, w.level, t.mean, t.spread


class _Table:
    """Every pair of scores from ``low`` to ``high``, and what is told of each before anything is counted."""

    def __init__(self, low: int, high: int, shape: tuple[float, ...]):
        side = np.arange(low, high + 1)
        self.low, self.high, self.shape = low, high, shape
        self.home, self.away = (x.ravel() for x in np.meshgrid(side, side, indexing="ij"))
        self.margin, self.total = self.home - self.away, self.home + self.away
        self.won = self.margin < 0, self.margin == 0, self.margin > 0
        self.first = np.argsort(self.total, kind="stable")  # Cells of one total stand together, to be summed.
        self.starts = np.searchsorted(self.total[self.first], np.arange(2 * low, 2 * high + 1))

    def ways(self) -> tuple[tuple[np.ndarray, ...], ...]:
        """The groups that each cell is counted in."""
        h, a, many = self.home - self.low, self.away - self.low, self.high - self.low + 1
        return (h, a), (np.abs(self.margin),), (np.minimum(h, a) * many + np.maximum(h, a),)

    def plain(self, rows: np.ndarray) -> np.ndarray:
        """Games by cells."""
        mean, spread, close, level, total, wide = rows.T[:, :, None]
        ends = np.arange(2 * self.low - 1, 2 * self.high + 1) + 0.5
        kept = np.maximum(np.diff(np.interp((ends - total) / wide, GRID, self.shape), axis=1), LEAST)
        more = np.clip(np.maximum(self.total, 0.3) / total, 0.2, 4)
        by = np.sqrt(more)

        if TIES:

            def beaten(k):
                return _above(np.where(k == 0, level, np.where(k == -1, -level, k + 0.5)), mean * more, spread * by, close * by, level)

            out = np.maximum(beaten(self.margin - 1) - beaten(self.margin), 0) + LEAST
        else:  # Margins of one total stand two apart.
            low, high = (_above(self.margin + k, mean * more, spread * by, close * by, 0.0) for k in (-1, 1))
            out = np.maximum(low - high, 0) + LEAST
        summed = np.add.reduceat(out[:, self.first], self.starts, axis=1)
        out *= (kept / summed)[:, self.total - 2 * self.low]
        return out / out.sum(1, keepdims=True)

    def apart(self, rows: np.ndarray, plain: np.ndarray) -> np.ndarray:
        """In logs, how much likelier each cell is than in ``plain`` if each side scores by itself, as counts go."""
        side = np.arange(self.low, self.high + 1)
        held = np.array([lgamma(k + 1) for k in side])
        home, away = (np.maximum((rows[:, 4] + way * rows[:, 0]) / 2, 0.03 * rows[:, 4])[:, None] for way in (1, -1))
        home, away = (side * np.log(x) - x - held for x in (home, away))
        return (home[:, :, None] + away[:, None, :]).reshape(plain.shape) - np.log(plain)


def _drawn(plain: np.ndarray, apart: np.ndarray, far: float) -> np.ndarray:
    """The table drawn this far to sides that score by themselves."""
    out = np.log(plain) + far * apart
    out = np.exp(out - out.max(1, keepdims=True))
    return out / out.sum(1, keepdims=True)


def _far(plain: np.ndarray, apart: np.ndarray, at: np.ndarray) -> float:
    """How far to draw it for past games, which came ``at`` these cells, to be likeliest. That has one top, halved for."""
    came, low, high = float(apart[np.arange(len(at)), at].sum(dtype=float)), 0.0, 1.0
    if came <= float((plain * apart).sum(dtype=float)):
        return 0.0
    for _ in range(6):
        far = (low + high) / 2
        low, high = (far, high) if came > float((_drawn(plain, apart, far) * apart).sum(dtype=float)) else (low, far)
    return (low + high) / 2


@dataclass(frozen=True)
class Exact:
    """The chance of every score of one game."""

    home: np.ndarray = field(repr=False)
    away: np.ndarray = field(repr=False)
    chances: np.ndarray = field(repr=False)
    """Of each pair of ``home`` and ``away``. They sum to one."""

    def chance(self, asked: Callable) -> float:
        """The chance of what is asked of the points of both sides, given as arrays: ``lambda home, away: home + away > 45``."""
        return float(self.chances[np.asarray(asked(self.home, self.away), bool)].sum())

    def of(self, home: int, away: int) -> float:
        """The chance of this score."""
        return self.chance(lambda h, a: (h == home) & (a == away))

    def most(self, many: int = 5) -> list[tuple[tuple[int, int], float]]:
        """The likeliest scores, the likeliest first."""
        order = np.argsort(-self.chances, kind="stable")[:many]
        return [((int(self.home[i]), int(self.away[i])), float(self.chances[i])) for i in order]


@dataclass(frozen=True)
class Lands:
    """What :func:`learn` found of where scores land in a sport."""

    table: _Table = field(repr=False)
    often: np.ndarray = field(repr=False)
    """How much oftener than told each score comes."""
    alone: float = 0.0
    """How far each side scores by itself, one point at a time, from none to one."""

    def of(self, told: Told) -> Exact:
        """Every score of a game to come, from what ``Scores.forecast`` told of it."""
        table, winner = self.table, told.winner
        rows = np.array([_row(told)])
        out = table.plain(rows)
        if self.alone:
            out = _drawn(out, table.apart(rows, out), self.alone)
        out = out[0] * self.often
        away, home = winner.away, winner.home
        for cells, chance in zip(table.won, (away, max(0.0, 1 - home - away), home), strict=True):
            out[cells] *= max(chance, 1e-9) / max(out[cells].sum(), LEAST)
        return Exact(table.home, table.away, out / out.sum())


def _counted(plain: np.ndarray, seen: np.ndarray, ways) -> np.ndarray:
    """How much oftener than told each cell comes. ``seen`` is how often it did."""
    often, held = np.ones(plain.shape[1], plain.dtype), [np.ones(max(x.max() for x in groups) + 1) for groups in ways]
    for _ in range(SWEEPS):
        for i, groups in enumerate(ways):
            told = often * ((1 / (plain @ often)) @ plain)
            came, due = (sum(np.bincount(x, n, len(held[i])) for x in groups) for n in (seen, told))
            due = due / held[i]  # As if this way had not been counted yet.
            size = (due**2).sum()
            stray = (((came - due) ** 2 - due).sum() - SURE * np.sqrt(2 * size)) / size
            new = (came * stray + 1) / (due * stray + 1) if stray > 0 else np.ones(len(due))
            for x in groups:
                often = often * (new / held[i])[x].astype(plain.dtype)
            held[i] = new
    return often


def learn(found: Found) -> Lands:
    """Where scores land, from the past games :func:`statseye.scores.fit` was given.

    Each past game is told from what was out before it. Raises ``ValueError`` where the points of each side
    cannot be read off the margin and the total, as in cricket or volleyball."""
    games = found.games
    margin, total = np.array([g.game.margin for g in games]), np.array([g.total for g in games])
    home, away = (total + margin) / 2, (total - margin) / 2
    if (home % 1).any() or (away % 1).any() or min(home.min(), away.min()) < 0:
        raise ValueError("margins and totals must be of the same points, whole and from nothing up")
    home, away = home.astype(int), away.astype(int)
    least, most = int(min(home.min(), away.min())), int(max(home.max(), away.max()))
    table = _Table(max(0, int(least * 0.75 - 3)), int(most * 1.25 + 3), found.sport.shape)

    model, rows = Scores(found.winner.settings, found.sport), []
    waiting = iter(sorted(games, key=lambda g: (g.game.ready, g.game.contest.event)))
    after = next(waiting, None)
    for g in games:
        while after and after.game.ready <= g.game.contest.at:
            model.learn(after)
            after = next(waiting, None)
        rows.append(_row(model.forecast(g.game.contest)))
    use = slice(max(int(WARM * len(games)), len(games) - MOST // len(table.home)), None)
    rows, many = np.array(rows)[use], table.high - table.low + 1
    plain = np.concatenate([table.plain(rows[i : i + 100]).astype(np.float32) for i in range(0, len(rows), 100)])
    at = (home[use] - table.low) * many + away[use] - table.low
    alone = 0.0
    if ALONE:
        apart = table.apart(rows, plain).astype(np.float32)
        if alone := _far(plain, apart, at):
            plain = _drawn(plain, apart, alone)
    return Lands(table, _counted(plain, np.bincount(at, minlength=many * many), table.ways()), alone)
