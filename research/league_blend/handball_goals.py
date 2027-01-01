"""Test total goals in earlier handball wins. See handball_goals.md."""

from collections import defaultdict
from math import fsum

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v41"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.totals = defaultdict(list) if sport == "handball" else None
        self.team_games = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self.totals is None:
            return
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            c = g.contest
            self.totals[c.season].append(g.total)
            for team, side in zip(names(c), (1, -1), strict=True):
                self.team_games[c.season, team].append((g.total, side * g.margin > 0))

    def adjustment(self, game):
        if self.totals is None or game.neutral:
            return 0.0
        home, away = (self.team_games.get((game.season, t)) for t in names(game))
        scale = self._match(game).scale
        if not home or not away or scale < 1e-140:
            return 0.0
        totals = self.totals[game.season]
        mean = fsum(totals) / len(totals)

        def effect(games):
            return fsum(mean - goals for goals, won in games if won) / (len(games) + 4)

        return _clip(0.30 * (effect(home) - effect(away)) / scale, 0.25)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, strength.adjusted(p, self.adjustment(game))


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if (abs(shift) > 0.25 + 1e-12).any():
        raise ValueError("Handball goal adjustment exceeded limit")
    print("Mean slopes", *adjustment_slopes(p, y).mean(0))
    changed = changed_picks(p)
    values = scores(p, y)
    for side, mask in (("host", shift > 1e-12), ("visitor", shift < -1e-12)):
        old, new = values[mask].sum(0)
        print(side, mask.sum(), "changed", changed[mask].sum(), "total changes", *(new - old))
    return handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
