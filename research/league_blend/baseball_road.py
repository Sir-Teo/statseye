"""Check visitors after four straight road dates. See baseball_road.md."""

from collections import Counter, defaultdict
from math import log

from statseye.any_sport import DAY, names

from .baseball_streak import preserve_favorites, run_study
from .sports import VERSIONS

Baseline = VERSIONS["v47"][1]


class Trial(Baseline):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.shifts = shifts
        self.appearances = Counter()
        self.road = defaultdict(dict)

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        for result in games:
            c = result.contest
            for side, team in enumerate(names(c)):
                key = c.season, team
                self.appearances[key] += 1
                dates = self.road[key]
                dates[c.at] = dates.get(c.at, True) and side == 1 and not c.neutral

    def offset(self, game, p):
        if self._baseball is None or game.neutral:
            return 0.0
        home, away = names(game)
        if min(self.appearances[game.season, t] for t in (home, away)) < 2:
            return 0.0
        dates = self.road.get((game.season, away), {})
        if not all(dates.get(game.at - i * DAY) for i in range(1, 5)):
            return 0.0
        return min(0.03, abs(log(p.home / p.away)) / 2)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, preserve_favorites(p, self.offset(game, p), self.shifts)


if __name__ == "__main__":
    run_study(__file__, __doc__, (Baseline, Trial), [True, True, False, False, False, False])
