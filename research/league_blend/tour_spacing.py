"""Test the time between earlier tennis matches. See tour_spacing.md."""

from collections import defaultdict
from math import fsum

from statseye.any_sport import DAY, names

from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline = VERSIONS["v47"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.dates = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is not None:
            for g in games:
                for player in names(g.contest):
                    self.dates[player].append(g.contest.at)

    def spacing(self, player, at):
        gaps = []
        previous = last = None
        for when in self.dates.get(player, ()):
            if when != last:
                previous, last = last, when
            if 0 < at - when <= 365 * DAY:
                gaps.append(0 if previous is None else min(30, (when - previous) / DAY))
        return fsum(gaps) / (len(gaps) + 2)

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral:
            return q, a, p
        h, v = names(game)
        if not min(self.counts[h], self.counts[v]):
            return q, a, p
        gap = self.spacing(h, game.at) - self.spacing(v, game.at)
        return q, a, adjusted(p, max(-0.15, min(0.15, 0.025 * gap)))


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [False, False],
        months=(7, 3, 5, 9),
        baseline=Baseline,
        control="v47",
        previous="tour_runs.csv",
    )
