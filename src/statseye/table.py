"""The rest of a season in any sport of two sides: where everybody may end up.

    from statseye.adapt import fit
    from statseye.table import play_out

    found = fit(past)
    end = play_out(past, coming, found, points=(3, 1, 0))
    end.first["Reds"], end.points("Reds", 0.8)

The games to come are played many times over by the strength filter. Each time everybody's strength is drawn
once from what is not known of it, put right by :mod:`statseye.doubt`, and drifts from there as the filter says
strengths do. So a side that is better than it seems is so in all its games, and the table ranges as widely as
it should. The table goes by points, then by the sum of the margins, then by lot. Rules of a competition's own,
such as games between those who are level, groups or play-offs, are for ``statseye.engine.season``.
"""

from collections.abc import Callable, Iterable, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, replace

import numpy as np

from .adapt import Fitted, Played
from .doubt import Wider, learn
from .skill import DAY, Contest, Forecast


def _name(side) -> str:
    """The name of a side: its ``team:`` part."""
    found = [p for p in side if p.startswith("team:")]
    if len(found) != 1:
        raise ValueError("each side of a season has one team: part")
    return found[0].removeprefix("team:")


@dataclass(frozen=True)
class End:
    """The table at the end, as often as it was played out."""

    teams: tuple[str, ...]
    now: dict[str, float]
    """Points as the season stands."""
    left: dict[str, int]
    """Games each still has."""
    totals: np.ndarray = field(repr=False)
    """Points at the end, seasons by teams."""
    places: np.ndarray = field(repr=False)
    """Places at the end from 1, seasons by teams."""
    wider: Wider

    def points(self, team: str, share: float = 0.8) -> tuple[float, float, float]:
        """The mean of a team's points at the end, and the range that holds this share of them."""
        held = self.totals[:, self.teams.index(team)]
        low, high = np.quantile(held, [(1 - share) / 2, (1 + share) / 2], method="nearest")
        return float(held.mean()), float(low), float(high)

    def top(self, places: int) -> dict[str, float]:
        """Everybody's chance to end among the first so many."""
        return dict(zip(self.teams, (self.places <= places).mean(0).tolist(), strict=True))

    @property
    def first(self) -> dict[str, float]:
        return self.top(1)

    @property
    def last(self) -> dict[str, float]:
        return dict(zip(self.teams, (self.places == len(self.teams)).mean(0).tolist(), strict=True))


def play_out(past: Iterable[Played], coming: Iterable[Contest], found: Fitted, *,
             points: Sequence[float] = (1, 0, 0), wider: Wider | None = None, times: int = 10_000,
             seed: int = 1, settle: Callable[[Contest, Forecast], Forecast] | None = None) -> End:
    """Play out the games ``coming``, which are of one season, on top of those of it in ``past``.

    ``points`` are for a win, a level game and a loss. ``found`` is what ``statseye.adapt.fit`` found from
    ``past``, which may hold earlier seasons and other competitions too: only games of the same season and
    competition as those to come count for the table. ``wider`` is worked out if it is not given.
    ``settle`` may change what is told of each game, see :mod:`statseye.starter`."""
    past, coming = list(past), sorted(coming, key=lambda c: (c.at, c.event))
    if len({(c.season, c.where) for c in coming}) != 1:
        raise ValueError("give the games to come of one season and one competition")
    s = found.settings
    if s.each:
        raise ValueError("where a side is a pair of people there is no table of teams")
    if len(points) != 3 or not points[0] > points[2]:
        raise ValueError("points are for a win, a level game and a loss, and a win is worth most")
    if times < 1:
        raise ValueError("play it out at least once")
    season, where = coming[0].season, coming[0].where
    begun = [g for g in past if (g.contest.season, g.contest.where) == (season, where)]
    if {g.contest.event for g in past} & {c.event for c in coming}:
        raise ValueError("a game is both over and to come")
    # A postponed game still counts. Its original date would add drift for days
    # the model has already learned from, so play it at the latest result.
    last = max((g.contest.at for g in past), default=coming[0].at)
    coming = [replace(c, at=last) if c.at < last else c for c in coming]
    held = [(c, tuple(map(_name, (c.home, c.away)))) for c in (*(g.contest for g in begun), *coming)]
    teams = tuple(sorted({t for _, two in held for t in two}))
    place = {t: i for i, t in enumerate(teams)}
    win, level, lose = map(float, points)

    now, gaps, left = np.zeros(len(teams)), np.zeros(len(teams)), dict.fromkeys(teams, 0)
    for g in begun:
        a, b = (place[_name(side)] for side in (g.contest.home, g.contest.away))
        one, two = (win, lose) if g.margin > 0 else (lose, win) if g.margin < 0 else (level, level)
        now[a], now[b] = now[a] + one, now[b] + two
        gaps[a], gaps[b] = gaps[a] + g.margin, gaps[b] - g.margin
    wider = learn(past, s) if wider is None else wider
    model = found.model()
    model.move(coming[0].at, season)
    parts = {}
    for c, two in held:
        parts.update(zip(two, (c.home, c.away), strict=True))
    _, cov = model.joint([parts[t] for t in teams])
    rng = np.random.default_rng(seed)
    root = np.linalg.cholesky(cov + 1e-9 * np.eye(len(teams)) * max(1e-9, np.trace(cov)))
    off = wider.times * rng.standard_normal((times, len(teams))) @ root.T
    luck, wide = wider.luck(model.luck), model.level
    drift = s.kinds["team"].drift * s.scale * wider.times if "team" in s.kinds else 0.0
    totals, sums, at = np.tile(now, (times, 1)), np.tile(gaps, (times, 1)), coming[0].at
    ahead = deepcopy(model)
    for c in coming:
        if c.at > at and drift:
            off += drift * np.sqrt((c.at - at) / DAY) * rng.standard_normal(off.shape)
        at = c.at
        a, b = (place[_name(side)] for side in (c.home, c.away))
        longer = s.long if c.long else 1.0
        told = ahead.forecast(c)
        if settle:
            told = settle(c, told)
            wide = told.level
        margin = told.mean + longer * (off[:, a] - off[:, b]) + luck * rng.standard_normal(times)
        came = np.where(np.abs(margin) <= wide, 0, np.sign(margin)) if s.draws or settle else np.sign(margin)
        for i, way in ((a, 1), (b, -1)):
            totals[:, i] += np.where(came == way, win, np.where(came == 0, level, lose))
            sums[:, i] += way * np.where(came == 0, 0.0, margin)
            left[teams[i]] += 1
    order = np.lexsort((rng.random(totals.shape), -sums, -totals), axis=1)
    places = np.empty_like(order)
    np.put_along_axis(places, order, np.arange(1, len(teams) + 1)[None], axis=1)
    return End(teams, dict(zip(teams, now.tolist(), strict=True)), left, totals, places, wider)


__all__ = ["End", "play_out"]
