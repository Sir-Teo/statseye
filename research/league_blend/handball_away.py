"""Compare recent handball away schedules. See handball_away.md."""

from collections import defaultdict
from functools import partial

import numpy as np

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v37"][1]


class Trial(Baseline):
    def __init__(self, *, sport, audit=None, **options):
        super().__init__(sport=sport, **options)
        self.audit = audit
        self.played = set()
        self.away = defaultdict(list) if sport == "handball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.away is None:
            return
        for g in games:
            c = g.contest
            home, visitor = names(c)
            self.played.update(((c.season, home), (c.season, visitor)))
            if not c.neutral:
                self.away[c.season, visitor].append(c.at)

    def adjustment(self, game):
        if self.away is None or game.neutral:
            return 0.0
        h, v = ((game.season, t) for t in names(game))
        if h not in self.played or v not in self.played:
            return 0.0

        def count(team):
            return sum(0 < game.at - at <= 14 * DAY for at in self.away.get(team, ()))

        return _clip(0.10 * (count(h) - count(v)), 0.20)

    def components(self, game):
        q, a, p = super().components(game)
        if self.audit is not None:
            self.audit.append((q, self.prior))
        return q, a, strength.adjusted(p, self.adjustment(game))


def disagreements(p, y, audit, restart):
    """Use the wider archive's history thresholds for this separate comparison."""
    quick, prior = zip(*audit, strict=True)
    eligible = np.asarray(prior) >= (2 if restart else 20)
    forecasts = np.stack((quick, p[:, 0], p[:, 1]), axis=1)
    differ = changed_picks(forecasts[:, :2])
    revised = changed_picks(p)
    correct = scores(forecasts, y)[:, :, 2]
    for label, mask in (("different", differ), ("same", ~differ)):
        group = eligible & mask
        print(
            label, group.sum(), "revised", revised[group].sum(), "correct", *correct[group].sum(0)
        )


def evaluate(results, seasons, cutoff, restart):
    audit = []
    p, y, years = paired_models(
        "handball",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, audit=audit),
        check_inputs=True,
    )
    disagreements(p, y, audit, restart)
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if (abs(shift) > 0.20 + 1e-12).any():
        raise ValueError("Unexpected handball away adjustment")
    print("Mean slopes", *adjustment_slopes(p, y).mean(0))
    values = scores(p, y)
    changed = changed_picks(p)
    for side, mask in (("host", shift > 1e-12), ("visitor", shift < -1e-12)):
        old, new = values[mask].sum(0)
        print(side, mask.sum(), "changed", changed[mask].sum(), "total changes", *(new - old))
    return handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
