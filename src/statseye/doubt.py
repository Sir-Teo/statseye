"""How unsure a strength really is, learned from past games.

    from statseye.doubt import learn

    found = fit(past)
    wider = learn(past, found.settings)
    Strengths.skilled(found.model(), sides, wider=wider)    # seasons that range as widely as they should

A filter that finds its settings from who won cannot see how large its doubts are: make every strength, drift
and noise as many times larger and each forecast of a winner stays the same. It tells them too small. One game
does not show that, as its luck is told that much too large. Many games of one side do: where its strength was
wrong, all of them go wrong the same way. So the filter is stopped now and then in the past, the games that
follow are told from there, and the surprises of each two of them are set against what the filter's own doubt
says they share. Who wins the next game is told as before. Only what rests on many games changes.

This helped on invented leagues. On 50 real seasons of eight leagues it did not bring the ranges of the final
points nearer to what they state: they were good as told. See ``research/ranges``.
"""

from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from math import sqrt

import numpy as np

from ._rerun import Parts
from .adapt import Played, replay
from .skill import DAY, Settings, Skill, apiece

WARM = 0.2
"""The share of the games that the filter only learns from."""
EACH = 10
"""About how many games of each side are told from one stop."""
MOST, FEW = 400, 40
"""The most and the fewest games told from one stop."""
UNSURE = 2.0
"""How unsure the square of the answer is before any game is read. It is thought to be one."""
LUCK = 0.25
"""The share of the luck told, squared, that is always left."""


@dataclass(frozen=True)
class Wider:
    """What :func:`learn` found."""

    times: float
    """How many times as large as told the doubt about a strength is. It is never less than one, as the filter
    errs to the other side, and few games would narrow by chance what was told well."""
    unsure: float
    """How unsure ``times`` is itself, about."""
    doubt: float
    """What the filter did not know of a gap in strength, in points, in a usual past game."""
    stops: int
    """How often the filter was stopped. With none, nothing was learned and ``times`` is one."""

    def luck(self, told: float) -> float:
        """The luck of one game, in points. More of what strays is doubt, so less of it is luck."""
        return sqrt(max(told**2 - (self.times**2 - 1) * self.doubt**2, LUCK * told**2))


def _shared(model: Skill, some: list[Played], at: float) -> np.ndarray:
    """What the filter says the surprises of each two games share, in points squared."""
    s, n = model.settings, len(some)
    played = [apiece(g.contest) if s.each else g.contest for g in some]
    _, cov = model.joint([c.home for c in played] + [c.away for c in played])
    gap = np.hstack([np.eye(n), -np.eye(n)])
    names = sorted({p for c in played for side in (c.home, c.away) for p in side})
    moves = [getattr(s.kinds.get(p.split(":", 1)[0]), "drift", 0.0) * s.scale for p in names]
    parts = np.array([[c.home.get(p, 0.0) - c.away.get(p, 0.0) for p in names] for c in played]) * moves
    days = np.array([(c.at - at) / DAY for c in played])
    longer = np.array([s.long if c.long else 1.0 for c in played])
    # What drifts until the earlier of two games is in both.
    return (gap @ cov @ gap.T + parts @ parts.T * np.minimum.outer(days, days)) * np.outer(longer, longer)


def learn(games: Iterable[Played], settings: Settings) -> Wider:
    """How far the doubt told with these settings is from what past games show, in any order.

    Give the games the settings were found from, or later ones too. A few hundred are needed to say much."""
    games = list(games)
    quick = Parts(games, settings.about)
    if quick.can(settings):  # The same numbers, sooner.
        asked, doubts = quick.asked, quick.forecasts(settings)[3]
    else:
        told, _ = replay(games, settings)
        asked, doubts = [g for g, _ in told], np.array([f.doubt for _, f in told])
    if not asked:
        raise ValueError("give past games")
    first = int(WARM * len(asked))
    done = sorted(games, key=lambda g: (g.ready, g.contest.event))
    sides = len({frozenset(side) for g in asked for side in (g.contest.home, g.contest.away)})
    many = int(min(MOST, max(FEW, EACH * sides / 2)))
    model, learned, stops, up, down = Skill(settings), 0, 0, 0.0, 0.0
    for i in range(first, len(asked) - many // 2, many):
        begin = asked[i].contest
        while learned < len(done) and done[learned].ready <= begin.at:
            g = done[learned]
            model.learn(g.contest, g.margin, g.line, g.measures or {}, g.did)
            learned += 1
        some = [g for g in asked[i : i + many] if g.contest.season == begin.season]
        if not learned or len(some) < 2:
            continue
        stopped = deepcopy(model)  # What is asked of days ahead moves a filter on.
        stopped.move(begin.at, begin.season)
        shared = _shared(stopped, some, begin.at)
        np.fill_diagonal(shared, 0.0)
        off = np.array([g.margin - stopped.forecast(g.contest).mean for g in some])
        usual = float((off**2).mean())
        if usual > 0:
            up += float(off @ shared @ off) / 2 / usual**2
            down += float((shared**2).sum()) / 2 / usual**2
            stops += 1
    trust = down + UNSURE**-2
    square = max((up + UNSURE**-2) / trust, 1.0)
    doubt = sqrt(float(np.mean(doubts[first:] ** 2)))
    return Wider(sqrt(square), 1 / sqrt(trust) / 2 / sqrt(square), doubt, stops)


__all__ = ["Wider", "learn"]
