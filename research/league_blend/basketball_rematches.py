"""Evaluate the result of the most recent basketball rematch. See basketball_rematches.md."""

from collections import defaultdict
from math import exp

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from . import basketball_openers, home_week
from .sports import VERSIONS

Baseline = VERSIONS["v43"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.meetings = {} if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.meetings is None:
            return
        results = defaultdict(list)
        for g in games:
            c = g.contest
            x, y = names(c)
            value = (g.margin > 0) - (g.margin < 0)
            results[c.season, x, y].append(value)
            results[c.season, y, x].append(-value)
        for key, values in results.items():
            self.meetings[key] = games[0].contest.at, sum(values) / len(values)

    def components(self, game):
        q, a, p = super().components(game)
        if self.meetings is None or game.neutral or (q.home - q.away) * (a.home - a.away) <= 0:
            return q, a, p
        meeting = self.meetings.get((game.season, *names(game)))
        if not meeting:
            return q, a, p
        when, record = meeting
        if not record or not 0 < game.at - when <= 60 * DAY:
            return q, a, p
        win = p.home / (p.home + p.away * exp(0.05 * record))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def openings():
    return basketball_openers.openings(models=(Baseline, Trial), steps=("v43-trial",))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v42",  # The v43 archive reuses v42. Only tennis changed.
        0.05,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
