"""Test season goal shares together with scoring rates. See hockey_share.md."""

from collections import Counter
from math import log

from statseye.any_sport import names
from statseye.league_blend import _clip

from .hockey_conceded import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v52"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        self.enabled = sport == "ice-hockey" and options.get("draws", "auto") == "auto"
        self.count = Counter()
        self.goals = Counter()
        self.net = Counter()
        super().__init__(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        if self.enabled:
            for g in games:
                if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                    continue
                c = g.contest
                h, a = names(c)
                for team in (None, h, a):
                    self.count[c.season, team] += 1
                    self.goals[c.season, team] += g.total
                self.net[c.season, h] += g.margin
                self.net[c.season, a] -= g.margin

    def components(self, game):
        q, a, p = super().components(game)
        league = game.season, None
        h, v = ((game.season, t) for t in names(game))
        if (
            not self.enabled
            or game.neutral
            or not self.count[h]
            or not self.count[v]
            or self.goals[league] < 1e-140
        ):
            return q, a, p
        mean = self.goals[league] / self.count[league]

        def value(t):
            goals = self.goals[t] + 10 * mean
            share = self.net[t] / goals
            relative = goals / (mean * (10 + self.count[t]))
            return share**2 + 0.20 * log(relative)

        return q, a, adjusted(p, _clip(value(v) - value(h), 0.20))


if __name__ == "__main__":
    run(
        __file__,
        __doc__,
        (Baseline, Trial),
        expected=False,
        mixture=dict(
            intervals=383,
            passing=129,
            width=0.342054613,
            passing_ties=117,
            gains=77,
            gains_at_ties=87,
        ),
    )
