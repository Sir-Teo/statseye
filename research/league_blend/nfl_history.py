"""Evaluate season margins and Quick for American football. See nfl_history.md."""

from collections import Counter
from math import exp, log

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip, _logit, _win

from . import nfl_form
from .sports import VERSIONS

Baseline = VERSIONS["v27"][1]


class SeasonMargins:
    """Track current-season records for the two NFL comparisons."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "american-football"
        self.count = Counter()
        self.margin = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if not self.enabled:
            return
        for result in games:
            game = result.contest
            for team, side in zip(any_sport.names(game), (1, -1), strict=True):
                key = game.season, team
                self.count[key] += 1
                self.margin[key] += side * result.margin

    def components(self, game):
        q, a, p = super().components(game)
        home, away = ((game.season, team) for team in any_sport.names(game))
        if not self.enabled or p.draw >= 1 / 3 or not self.count[home] or not self.count[away]:
            return q, a, p

        def rate(key):
            return self.margin[key] / (4 + self.count[key])

        season = 2 * (rate(home) - rate(away)) / self._adaptive._scale
        if not game.neutral:
            season += 0.30
        z = log(p.home / p.away)
        shift = self.shift(home, away, season, _logit(_win(q)), z)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Trial(SeasonMargins, Baseline):
    def shift(self, home, away, season, quick, z):
        target = (400 * season + self.prior * quick) / (400 + self.prior)
        return _clip(0.15 * (target - z), 0.30) * min(1, abs(z) / 0.40)


if __name__ == "__main__":
    nfl_form.run((Baseline, Trial), __file__, __doc__, expected=[False, True, True], slopes=True)
