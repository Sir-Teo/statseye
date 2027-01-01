"""Check basketball back-to-backs by the visitor's previous venue."""

from collections import defaultdict
from math import exp

from statseye import any_sport
from statseye.adaptive import Chances

from . import home_week
from .sports import VERSIONS

Baseline = VERSIONS["v32"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.venues = defaultdict(set) if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.venues is None:
            return
        for g in games:
            c = g.contest
            for name, side in zip(any_sport.names(c), (1, -1), strict=True):
                self.venues[c.season, c.at, name].add(0 if c.neutral else side)

    def shift(self, game):
        if self.venues is None or game.neutral:
            return 0.0
        home, away = any_sport.names(game)
        yesterday = game.at - any_sport.DAY
        venues = self.venues.get((game.season, yesterday, away))
        if not venues:
            return 0.0
        if (game.season, yesterday, home) in self.venues:
            return 0.10
        if len(venues) == 1 and self.rest_edge(game) == 1:
            return 0.10 * next(iter(venues))
        return 0.0

    def components(self, game):
        q, a, p = super().components(game)
        shift = self.shift(game)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v30",
        0.10,
        expected=False,
        control="basketball_gaps.csv",
    )
