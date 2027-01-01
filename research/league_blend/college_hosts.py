"""Test home games played by earlier college opponents. See college_hosts.md."""

from collections import defaultdict
from math import fsum

import numpy as np

from statseye.any_sport import names

from .college_margins import brier_terms, compare
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v50"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.history = defaultdict(list) if sport == "college-football" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.history is None:
            return
        for g in games:
            contest = g.contest
            h, a = names(contest)
            self.history[contest.season, h].append((a, not contest.neutral))
            self.history[contest.season, a].append((h, False))

    def schedule(self, season, team):
        games = self.history.get((season, team), ())
        if not games:
            return None
        counts = (
            sum(host and visitor != team for visitor, host in self.history[season, opponent])
            for opponent, _ in games
        )
        return fsum(counts) / (2 + len(games))

    def components(self, game):
        q, a, p = super().components(game)
        if self.history is None or game.neutral:
            return q, a, p
        home, away = (self.schedule(game.season, t) for t in names(game))
        if home is None or away is None:
            return q, a, p
        return q, a, adjusted(p, 0.25 * max(-1, min(1, home - away)))


def history_effect(restart, continuous):
    """Explain the change in half Brier on the exact same affected games."""
    p, y, years, shift = restart
    q, truth, seasons, step = continuous
    # Each restart can only skip an opening prefix of the same sorted games.
    keep = np.zeros(len(q), bool)
    for year in np.unique(years):
        indices = np.flatnonzero(seasons == year)
        keep[indices[-(years == year).sum() :]] = True
    if (
        not np.array_equal(years, seasons[keep])
        or not np.array_equal(y, truth[keep])
        or not np.allclose(shift, step[keep], atol=1e-12, rtol=0)
        or (abs(step[~keep]) > 1e-12).any()
    ):
        raise ValueError("College games or adjustments differ across histories")
    q = q[keep]
    # For error e and probability step d, the linear term is e dot d.
    # Change the baseline error first, then the step at the new baseline.
    carry = ((q[:, 0] - p[:, 0]) * (p[:, 1] - p[:, 0])).sum(1)
    linear, square = (brier_terms(q, y) - brier_terms(p, y)).T
    effects = np.column_stack((carry, linear - carry, square))
    print("Change per shared game from baseline, step and square", *effects.mean(0))
    return effects


if __name__ == "__main__":
    compare(__file__, __doc__, (Baseline, Trial), 0.25, [True, False], diagnostic=history_effect)
