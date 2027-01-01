"""Check handball wins over opponents with positive margins. See handball_quality.md."""

from collections import defaultdict
from math import fsum

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v49"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.records = defaultdict(list) if sport == "handball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.records is None:
            return
        for g in games:
            c = g.contest
            h, v = names(c)
            self.records[c.season, h].append((v, g.margin))
            self.records[c.season, v].append((h, -g.margin))

    def quality(self, season, team):
        games = self.records.get((season, team), ())
        if not games:
            return None
        credits = []
        for opponent, margin in games:
            if margin > 0:
                others = [m for t, m in self.records[season, opponent] if t != team]
                credits.append(max(0.0, fsum(others)) / (4 + len(others)))
        return fsum(credits) / (4 + len(games))

    def shift(self, game):
        if self.records is None or game.neutral:
            return 0.0
        h, v = (self.quality(game.season, t) for t in names(game))
        if h is None or v is None:
            return 0.0
        scale = self._match(game).scale
        return _clip(2 * (h - v) / scale, 0.25) if scale else 0.0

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
