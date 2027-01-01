"""Test venue-balanced absolute basketball margins. See basketball_margin_size.md."""

from collections import defaultdict

from statseye.any_sport import names

from . import basketball_openers, home_week
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.roles = defaultdict(lambda: [[0, 0.0], [0, 0.0]]) if sport == "basketball" else None
        self.played = set()

    def learn_day(self, games):
        super().learn_day(games)
        if self.roles is None:
            return
        for g in games:
            c = g.contest
            for role, team in enumerate(names(c)):
                self.played.add((c.season, team))
                if not c.neutral:
                    totals = self.roles[team][role]
                    totals[0] += 1
                    totals[1] += abs(g.margin)

    def estimate(self, team, scale):
        if team not in self.roles:
            return 0.0
        (h, home), (a, away) = self.roles[team]
        if not h or not a:
            return 0.0
        size = (home / h + away / a) / (2 * scale)
        n = 4 * h * a / (h + a)
        return (size - 0.8) * n / (60 + n)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if self.roles is None or game.neutral or not scale:
            return q, a, p
        teams = names(game)
        if any((game.season, team) not in self.played for team in teams):
            return q, a, p
        shift = 0.6 * sum(self.estimate(t, scale) for t in teams)
        if (q.home - q.away) * shift >= 0 or (a.home - a.away) * shift >= 0:
            return q, a, p
        return q, a, adjusted(p, max(-0.15, min(0.15, shift)))


def openings():
    return basketball_openers.openings(models=(Baseline, Trial), steps=("v54-trial",))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v53",
        0.15,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
