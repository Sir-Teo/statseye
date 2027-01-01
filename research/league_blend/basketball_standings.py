"""Basketball forecasts as season win rates settle. See basketball_standings.md."""

from collections import defaultdict
from math import exp, fsum

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import home_week
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v34"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.results = defaultdict(list) if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.results is None:
            return
        for g in games:
            h, v = names(g.contest)
            value = 1.0 if g.margin > 0 else 0.0 if g.margin < 0 else 0.5
            self.results[g.contest.season, h].append(value)
            self.results[g.contest.season, v].append(1 - value)

    def rating(self, season, name):
        past = self.results.get((season, name), ())
        if not past:
            return None
        rate = fsum(past) / len(past)
        even = max(0, 1 - abs(rate - 0.50) / 0.15)
        low = max(0, 1 - abs(rate - 0.30) / 0.15)
        return min(1, max(0, (len(past) - 30) / 40)) * (even - low)

    def components(self, game):
        q, a, p = super().components(game)
        if self.results is None:
            return q, a, p
        h, v = (self.rating(game.season, name) for name in names(game))
        if h is None or v is None or h == v:
            return q, a, p
        win = p.home / (p.home + p.away * exp(0.10 * (v - h)))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Verified),
        "v33",
        0.20,
        expected=True,
        control="basketball_gaps.csv",
        affected_tolerance=1e-12,
    )
