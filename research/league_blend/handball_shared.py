"""Check handball results against common opponents. See handball_shared.md."""

from collections import defaultdict
from itertools import product
from math import fsum

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v47"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.meetings = defaultdict(dict) if sport == "handball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.meetings is None:
            return
        for g in games:
            c = g.contest
            h, v = names(c)
            result = (g.margin > 0) - (g.margin < 0)
            role = int(not c.neutral)
            for team, other, sign in ((h, v, 1), (v, h, -1)):
                self.meetings[c.season, team].setdefault(other, []).append(
                    (role * sign, result * sign)
                )

    def shift(self, game):
        if self.meetings is None or game.neutral:
            return 0.0
        h, v = (self.meetings.get((game.season, t), {}) for t in names(game))
        differences, weights = [], []
        for opponent in h.keys() & v.keys():
            weight = 1 / (len(h[opponent]) * len(v[opponent]))
            for (r, x), (s, y) in product(h[opponent], v[opponent]):
                if r == s:
                    differences.append(weight * (x - y))
                    weights.append(weight)
        return _clip(0.50 * fsum(differences) / (4 + fsum(weights)), 0.25)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, strength.adjusted(p, self.shift(game))


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)
    if (abs(shift) > 0.25 + 1e-12).any():
        raise ValueError("Handball adjustment exceeded limit")
    print("Mean slopes", *adjustment_slopes(p, y).mean(0))
    return handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
