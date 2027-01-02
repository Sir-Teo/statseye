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

from collections.abc import Callable, Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, replace
from itertools import pairwise
from statistics import NormalDist

import numpy as np

from .adapt import Fitted, Played
from .doubt import Wider, learn
from .midgame import chances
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
    worth: float = 1.0
    """With results chosen, how many seasons the ones told are worth, as a share of those played out."""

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
             seed: int = 1, settle: Callable[[Contest, Forecast], Forecast] | None = None,
             chosen: Mapping[str, int] | None = None) -> End:
    """Play out the games ``coming``, which are of one season, on top of those of it in ``past``.

    ``points`` are for a win, a level game and a loss. ``found`` is what ``statseye.adapt.fit`` found from
    ``past``, which may hold earlier seasons and other competitions too: only games of the same season and
    competition as those to come count for the table. ``wider`` is worked out if it is not given.
    ``settle`` may change what is told of each game, see :mod:`statseye.starter`.

    ``chosen`` says how some of the games to come end, by their event: 1 where the home side wins, 0 where
    it is level and -1 where the away side wins. The seasons told are then those in which these games end
    so. That gives the points, and it also tells of the sides: whoever wins a game is likelier to be good."""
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
    chosen, weigh = dict(chosen or {}), np.zeros(times)
    if extra := set(chosen) - {c.event for c in coming}:
        raise ValueError(f"no such game to come: {min(extra)}")
    if not set(chosen.values()) <= {-1, 0, 1}:
        raise ValueError("a chosen result is 1, 0 or -1")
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
        middle = told.mean + longer * (off[:, a] - off[:, b])
        if c.event in chosen:
            margin, came, chance = _ended(chosen[c.event], middle, luck, wide if s.draws or settle else 0.0, rng)
            weigh += chance
        else:
            margin = middle + luck * rng.standard_normal(times)
            came = np.where(np.abs(margin) <= wide, 0, np.sign(margin)) if s.draws or settle else np.sign(margin)
        for i, way in ((a, 1), (b, -1)):
            totals[:, i] += np.where(came == way, win, np.where(came == 0, level, lose))
            sums[:, i] += way * np.where(came == 0, 0.0, margin)
            left[teams[i]] += 1
    worth = 1.0
    if chosen:
        share = np.exp(weigh - weigh.max())
        share /= share.sum()
        worth = float(1 / (times * (share**2).sum()))
        # Each season as often as the results chosen are likely in it, with one draw for all.
        kept = np.minimum(np.searchsorted(np.cumsum(share), (np.arange(times) + rng.random()) / times), times - 1)
        totals, sums = totals[kept], sums[kept]
    order = np.lexsort((rng.random(totals.shape), -sums, -totals), axis=1)
    places = np.empty_like(order)
    np.put_along_axis(places, order, np.arange(1, len(teams) + 1)[None], axis=1)
    return End(teams, dict(zip(teams, now.tolist(), strict=True)), left, totals, places, wider, worth)


_AT = np.linspace(-8, 8, 3201)
_BELOW = np.array([NormalDist().cdf(float(x)) for x in _AT])


def _ended(result: int, middle: np.ndarray, luck: float, wide: float, rng) -> tuple:
    """Margins of a game that ends so, its result, and the logarithm of how likely that was each time."""
    def below(x):
        return np.interp((x - middle) / luck, _AT, _BELOW)

    low, high = below(-wide), below(wide)
    if result == 0:
        return np.zeros_like(middle), 0, np.log(np.maximum(high - low, 1e-12))
    least, most = (high, np.ones_like(high)) if result > 0 else (np.zeros_like(low), low)
    drawn = np.interp(least + (most - least) * rng.random(len(middle)), _BELOW, _AT)
    margin = middle + luck * drawn
    # Far from what was likely the table above is too coarse, and the margin is then the least there is.
    margin = np.maximum(margin, wide) if result > 0 else np.minimum(margin, -wide)
    return margin, result, np.log(np.maximum(most - least, 1e-12))


def seeded(names: Sequence[str]) -> list[str | None]:
    """A draw in which the first named can meet the second only in the final, and so on. None is a bye."""
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("Name two sides or more, each once")
    order = [0]
    while len(order) < len(names):
        order = [x for i in order for x in (i, 2 * len(order) - 1 - i)]
    return [names[i] if i < len(names) else None for i in order]


def still_in(past: Iterable[Played], coming: Sequence[Contest]) -> list[str | None] | None:
    """The round of a cup of single games that is being played, in pairs as :func:`knock_out` takes them.

    ``past`` and ``coming`` are its games alone. Who won this round already has None beside them. It is None where
    that cannot be told: when no game is set, or when a level game leaves open who went through."""
    if not coming:
        return None
    season, last = coming[0].season, {}
    for g in sorted(past, key=lambda g: (g.contest.at, g.contest.event)):
        if g.contest.season == season:
            one, two = _name(g.contest.home), _name(g.contest.away)
            last[one], last[two] = g.margin > 0, g.margin < 0
    out = [n for c in sorted(coming, key=lambda c: (c.at, c.event)) for n in (_name(c.home), _name(c.away))]
    here = set(out)
    for name in sorted(n for n, won in last.items() if won and n not in here):
        out += [name, None]
    whole = len(here) == 2 * len(coming) and {c.season for c in coming} == {season}
    return out if whole and not len(out) & (len(out) - 1) else None


def knock_out(past: Iterable[Played], found: Fitted, draw: Sequence[str | None], parts: Mapping[str, Mapping],
              *, wider: Wider | None = None, times: int = 10_000, seed: int = 1, about: str = "",
              settle: Callable[[Contest, Forecast], Forecast] | None = None, drawn: bool = False,
              extra: float = 0.0) -> dict[str, list[float]]:
    """Play a cup out, all on neutral ground on the day after the last game: everybody's chance to win
    the first round, the second and so on to the cup.

    ``draw`` names the sides in the order of the bracket, as many as a power of two, with None for a bye.
    ``parts`` tells of each what :class:`~statseye.skill.Contest` calls its side. Each time strengths are
    drawn once for the whole cup. A level game is decided by lot, as by penalties, or is played on first where
    ``extra`` tells how long, as a share of a game. It is 1/3 in soccer, see ``research/pokal/through.md``.

    With ``drawn`` it is a cup that draws each round anew. ``draw`` is then the round that is known, in pairs of
    which the first is at home. Of later rounds who meets whom and who is at home is drawn each time. Only the
    final is on neutral ground."""
    past, s = list(past), found.settings
    names = [n for n in draw if n is not None]
    if s.each:
        raise ValueError("where a side is a pair of people there is no cup of teams")
    if len(draw) < 2 or len(draw) & (len(draw) - 1) or len(set(names)) != len(names):
        raise ValueError("a cup has 2, 4, 8 sides and so on, each once")
    if any(a is None and b is None for a, b in zip(draw[::2], draw[1::2], strict=True)):
        raise ValueError("two byes cannot meet")
    last = max(past, key=lambda g: (g.contest.at, g.contest.event)).contest
    wider = learn(past, s) if wider is None else wider
    model = found.model()
    model.move(last.at + DAY, last.season)
    n, rng = len(names), np.random.default_rng(seed)
    _, cov = model.joint([parts[t] for t in names])
    root = np.linalg.cholesky(cov + 1e-9 * np.eye(n) * max(1e-9, np.trace(cov)))
    off = wider.times * rng.standard_normal((times, n)) @ root.T
    luck, mean, wide = wider.luck(model.luck), np.zeros((n, n)), np.zeros((n, n))
    at_home = np.zeros((n, n)), np.zeros((n, n))
    on_neutral, on_home = np.full((n, n), 0.5), np.full((n, n), 0.5)  # Who goes through after a level game.
    for a in range(n):
        for b in range(n):
            for (middles, levels), neutral in (((mean, wide), True), (at_home, False)):
                if a == b or (neutral and b < a) or not (neutral or drawn):
                    continue
                c = Contest("cup", last.at + DAY, last.season, parts[names[a]], parts[names[b]], neutral, where=about)
                told = model.forecast(c)
                told = settle(c, told) if settle else told
                middles[a, b], levels[a, b] = told.mean, told.level if s.draws or settle else 0.0
                if extra:
                    won, level, _ = chances(told, 0, 1 - extra)
                    (on_neutral if neutral else on_home)[a, b] = won + level / 2
                if neutral:
                    on_neutral[b, a] = 1 - on_neutral[a, b]
                    middles[b, a], levels[b, a] = -middles[a, b], levels[a, b]
    place = {t: i for i, t in enumerate(names)}
    here, all_of = np.array([[-1 if t is None else place[t] for t in draw]] * times), np.arange(times)
    through: dict[str, list[float]] = {t: [] for t in names}
    while here.shape[1] > 1:
        on = []
        middles, levels, after = (*at_home, on_home) if drawn and here.shape[1] > 2 else (mean, wide, on_neutral)
        for i, j in pairwise(range(0, here.shape[1] + 1, 2)):
            a, b = here[:, i], here[:, j - 1]
            margin = middles[a, b] + off[all_of, a] - off[all_of, b] + luck * rng.standard_normal(times)
            level = np.abs(margin) <= levels[a, b]
            first = np.where(level, rng.random(times) < after[a, b], margin > 0)
            on.append(np.where(b < 0, a, np.where(a < 0, b, np.where(first, a, b))))
        here = np.stack(on, axis=1)
        if drawn:
            here = rng.permuted(here, axis=1)
        count = np.bincount(here.ravel(), minlength=n)
        for t, i in place.items():
            through[t].append(float(count[i] / times))
    return through


__all__ = ["End", "knock_out", "play_out", "seeded", "still_in"]
