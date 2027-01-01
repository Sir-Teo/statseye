"""Test opponent game counts weighted by college football margins. See college_gaps.md."""

from collections import defaultdict
from math import comb, fsum

import numpy as np

from statseye.any_sport import names

from .college_margins import compare
from .paired import VerifyTrial, changed_picks
from .report import scores
from .sports import VERSIONS
from .strength import adjusted

Baseline, Current = VERSIONS["v54"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.games = (
            defaultdict(list)
            if sport == "college-football" and options.get("draws", "auto") == "auto"
            else None
        )

    def learn_day(self, games):
        super().learn_day(games)
        if self.games is None:
            return
        for g in games:
            c = g.contest
            h, a = names(c)
            self.games[c.season, h].append((a, abs(g.margin)))
            self.games[c.season, a].append((h, abs(g.margin)))

    def gap(self, season, team, scale):
        games = self.games.get((season, team), ())
        n = len(games)
        if not n:
            return None
        return fsum(
            max(0, n - len(self.games[season, opponent])) * (1 + margin / scale)
            for opponent, margin in games
        ) / (n + 2)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if self.games is None or game.neutral or not scale:
            return q, a, p
        home, away = (self.gap(game.season, t, scale) for t in names(game))
        if home is None or away is None:
            return q, a, p
        return q, a, adjusted(p, max(-0.25, min(0.25, 0.05 * (away - home))))


class Verified(VerifyTrial, Current):
    trial = Trial


def pick_changes(p, y):
    """Count wins and losses among switches between two unique favorites."""
    fixtures = changed_picks(p)
    picks = p[fixtures]
    if ((picks == picks.max(2, keepdims=True)).sum(2) != 1).any():
        raise ValueError("The binary switch comparison requires unique favorites")
    correct = scores(picks, y[fixtures])[:, :, 2]
    gains = int(np.sum(correct[:, 1] > correct[:, 0]))
    losses = int(np.sum(correct[:, 1] < correct[:, 0]))
    # Illustrative only. An exact fair-coin test ignores dependence between fixtures.
    n = gains + losses
    tail = sum(comb(n, k) for k in range(min(gains, losses) + 1))
    return gains, losses, len(picks) - n, min(1.0, 2 * tail / 2**n)


def switches(restart, continuous):
    for label, (p, y, _, _) in zip(("restart", "continuous"), (restart, continuous), strict=True):
        print(label, "gained, lost, neither, two-sided p", *pick_changes(p, y))


if __name__ == "__main__":
    compare(
        __file__,
        __doc__,
        (Baseline, Verified),
        0.25,
        [True, True],
        require_more_picks=True,
        diagnostic=switches,
    )
