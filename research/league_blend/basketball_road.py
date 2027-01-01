"""Test basketball visitors after four away dates. See basketball_road.md."""

from collections import defaultdict

from statseye.any_sport import DAY, names

from . import basketball_openers, home_week
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v47"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.road = {} if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.road is None:
            return
        away = defaultdict(list)
        for g in games:
            c = g.contest
            h, a = names(c)
            away[c.season, h].append(False)
            away[c.season, a].append(not c.neutral)
        for key, roles in away.items():
            count = self.road.get(key, (None, 0))[1]
            self.road[key] = games[0].contest.at, count + 1 if all(roles) else 0

    def components(self, game):
        q, a, p = super().components(game)
        if self.road is None or game.neutral or (q.home >= q.away and a.home >= a.away):
            return q, a, p
        home, visitor = ((game.season, t) for t in names(game))
        if home not in self.road or visitor not in self.road:
            return q, a, p
        last, count = self.road[visitor]
        if count < 4 or not DAY <= game.at - last <= 4 * DAY:
            return q, a, p
        return q, a, adjusted(p, -0.15)


def openings():
    return basketball_openers.openings(models=(Baseline, Trial), steps=("v47-trial",))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v44",
        0.15,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
