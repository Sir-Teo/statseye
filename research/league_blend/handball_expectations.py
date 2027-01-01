"""Check handball results against earlier forecasts. See handball_expectations.md."""

from collections import defaultdict
from math import fsum

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v43"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.errors = defaultdict(list) if sport == "handball" else None

    def learn_day(self, games):
        batch = []
        if self.errors is not None:
            for g in games:
                c = g.contest
                expected = 0.0
                if self.prior >= 2 and self.prior > self.draws:
                    p = super().components(c)[2]
                    expected = p.home - p.away
                error = (g.margin > 0) - (g.margin < 0) - expected
                h, v = names(c)
                batch.append(((c.season, h), (c.season, v), error))
        super().learn_day(games)
        for h, v, error in batch:
            self.errors[h].append(error)
            self.errors[v].append(-error)

    def components(self, game):
        q, a, p = super().components(game)
        if self.errors is None or game.neutral:
            return q, a, p
        h, v = (self.errors.get((game.season, team)) for team in names(game))
        if not h or not v:
            return q, a, p
        gap = fsum(h) / (4 + len(h)) - fsum(v) / (4 + len(v))
        return q, a, strength.adjusted(p, _clip(0.5 * gap, 0.25))


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    return report(results, restart, p, y, years)


def report(results, restart, p, y, years):
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if (abs(shift) > 0.25 + 1e-12).any():
        raise ValueError("Handball adjustment exceeded limit")
    print("Mean slopes", *adjustment_slopes(p, y).mean(0))
    values = scores(p, y)
    changed = changed_picks(p)
    for name, mask in (
        ("switched", changed),
        ("held", ~changed),
        ("home", shift > 1e-12),
        ("away", shift < -1e-12),
    ):
        old, new = values[mask].sum(0)
        print(name, mask.sum(), "correct", old[2], new[2], "total changes", *(new - old)[:2])
    return handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
