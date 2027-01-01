"""Basketball home advantage and the sum of recent margins. See basketball_venue.md."""

from collections import defaultdict
from math import exp, fsum

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _clip

from . import home_week
from .sports import VERSIONS

Baseline = VERSIONS["v34"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.margins = defaultdict(list) if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.margins is None:
            return
        daily = defaultdict(list)
        for g in games:
            h, v = names(g.contest)
            daily[g.contest.season, h].append(g.margin)
            daily[g.contest.season, v].append(-g.margin)
        for key, values in daily.items():
            self.margins[key].append(values)

    def rating(self, season, team, scale):
        total = []
        count = 0
        for day in reversed(self.margins.get((season, team), ())):
            take = min(20 - count, len(day))
            total.append(fsum(_clip(x / scale, 2) for x in day) * take / len(day))
            count += take
            if count == 20:
                break
        return fsum(total) / (count + 4) if count else None

    @staticmethod
    def shift(combined, quick, adaptive):
        return _clip(0.15 * combined, 0.15)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if self.margins is None or game.neutral or not scale:
            return q, a, p
        h, v = (self.rating(game.season, name, scale) for name in names(game))
        if h is None or v is None or not h + v:
            return q, a, p
        shift = self.shift(h + v, q, a)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v34",
        0.15,
        expected=False,
        control="basketball_standings.csv",
        affected_tolerance=1e-12,
    )
