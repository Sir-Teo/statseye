"""Check handball margins in the same home or away role. See handball_margins.md."""

from collections import defaultdict
from math import fsum

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball, handball_confidence, strength
from .paired import adjustment_slopes
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v29"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.margins = defaultdict(list) if sport == "handball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.margins is not None:
            for g in games:
                if not g.contest.neutral:
                    for side, team in enumerate(names(g.contest)):
                        self.margins[g.contest.season, team, side].append(abs(g.margin))

    def adjustment(self, game):
        if self.margins is None or game.neutral:
            return 0.0
        match = self._match(game)
        if not min(match.seen) or not match.scale:
            return 0.0
        estimates = []
        for side, team in enumerate(names(game)):
            past = self.margins.get((game.season, team, side), ())
            total = fsum(min(2.5, m / match.scale) ** 2 - 1 for m in past)
            estimates.append(total / (len(past) + 4))
        return _clip(0.25 * (estimates[0] - estimates[1]), 0.25)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, strength.adjusted(p, self.adjustment(game))


class Strength(Baseline):
    """Apply the original extra margin weight on the common control."""

    def components(self, game):
        q, a, p = super().components(game)
        x = strength.shift(self, self._match(game), "hbl")
        return q, a, strength.adjusted(p, x)


def mixture_check(seasons, cutoff, restart, pair, y, years):
    """Compare existing trials on exactly the same matches and baseline predictions."""
    rec_years, records, rec_y = handball.replay(seasons, cutoff, restart)
    trials = {"venue": (pair, y, years), "records": (records, rec_y, rec_years)}
    for name, candidate in (("strength", Strength), ("confidence", handball_confidence.Trial)):
        trials[name] = paired_models(
            "handball", seasons, cutoff, restart, Baseline, candidate, check_inputs=True
        )
    for name, (forecasts, outcomes, labels) in trials.items():
        if not (
            np.array_equal(labels, years)
            and np.array_equal(outcomes, y)
            and np.array_equal(forecasts[:, 0], pair[:, 0])
        ):
            raise ValueError("Handball trials do not share a control")
        result = adjustment_slopes(forecasts, y).mean(0)
        print("Slope", name, *[f"{x:.9f}" for x in result])
        if not restart and not (result > 0).all():
            raise ValueError("Continuous handball mixture conclusion changed")


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    if (abs(z[:, 1] - z[:, 0]) > 0.25 + 1e-12).any():
        raise ValueError("Handball margin adjustment exceeded limit")
    passed = handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)
    if cutoff > min(seasons):
        mixture_check(seasons, cutoff, restart, p, y, years)
    return passed


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
