"""Use basketball results after one day off. See basketball_day_off.md."""

from collections import defaultdict
from math import fsum

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import basketball_openers, home_week
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v55"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.errors = defaultdict(list) if sport == "basketball" else None

    def learn_day(self, games):
        if self.errors is None:
            return super().learn_day(games)
        batch = []
        for g in games:
            c = g.contest
            eligible = [
                (team, sign)
                for team, sign in zip(names(c), (1, -1), strict=True)
                if self._adaptive.days_since(team, c) == 2
            ]
            if not eligible:
                continue
            expected = 0.0
            if self.prior >= 2 and self.prior > self.draws:
                p = super().components(c)[2]
                expected = p.home - p.away
            error = (g.margin > 0) - (g.margin < 0) - expected
            for team, sign in eligible:
                batch.append(((c.season, team), sign * error))
        super().learn_day(games)
        for key, error in batch:
            self.errors[key].append(error)

    def shift(self, game):
        if self.errors is None or game.neutral:
            return 0.0
        correction = 0.0
        for team, sign in zip(names(game), (1, -1), strict=True):
            gap = self._adaptive.days_since(team, game)
            if gap is None or gap <= 0:
                return 0.0
            if gap == 1 or 3 <= gap <= 9:
                errors = self.errors.get((game.season, team), ())
                correction += sign * fsum(errors) / (10 + len(errors))
        return _clip(0.20 * correction, 0.15)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, adjusted(p, self.shift(game))


def openings():
    return basketball_openers.openings(models=(Baseline, Trial), steps=("v55-trial",))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v55",
        0.15,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
