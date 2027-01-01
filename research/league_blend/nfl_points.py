"""Test attack and defense scoring rates in the NFL. See nfl_points.md."""

from collections import Counter
from math import log

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import nfl_form
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v42"][1]


class Trial(Baseline):
    def __init__(self, *, sport, path=None, **options):
        super().__init__(sport=sport, **options)
        self.games_played = Counter() if sport == "american-football" else None
        self.path = path
        self.points = Counter()
        self.allowed = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if self.games_played is None:
            return
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            c = g.contest
            self.games_played[c.season, None] += 2
            self.points[c.season, None] += g.total
            for team, side in zip(names(c), (1, -1), strict=True):
                self.games_played[c.season, team] += 1
                self.points[c.season, team] += (g.total + side * g.margin) / 2
                self.allowed[c.season, team] += (g.total - side * g.margin) / 2

    def target(self, game):
        league = game.season, None
        scale = self._adaptive._scale
        if self.games_played is None or scale < 1e-140 or self.points[league] < 1e-140:
            return None
        mean = self.points[league] / self.games_played[league]
        home, away = ((game.season, t) for t in names(game))
        if not self.games_played[home] or not self.games_played[away]:
            return None

        def estimate(team, opponent):
            attack = (self.points[team] + 4 * mean) / (self.games_played[team] + 4)
            conceded = (self.allowed[opponent] + 4 * mean) / (self.games_played[opponent] + 4)
            return attack * (conceded / mean)

        margin = estimate(home, away) - estimate(away, home)
        return 2 * margin / scale + (0 if game.neutral else 0.30)

    def components(self, game):
        q, a, p = super().components(game)
        target = self.target(game)
        if target is None or p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            step = fade = 0.0
        else:
            z = log(p.home / p.away)
            fade = min(1, abs(z) / 0.40)
            step = 0.10 * (target - z)
        if self.path is not None:
            self.path.append((step * fade, 0.20 * fade))
        return q, a, adjusted(p, _clip(step, 0.20) * fade)


if __name__ == "__main__":
    nfl_form.run(
        (Baseline, Trial),
        __file__,
        __doc__,
        expected=[False, True, True],
        slopes=True,
        version="v42",
        previous="nfl_experience.csv",
    )
