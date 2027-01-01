"""Test tour-relative strength on earlier tennis dates. See tour_rank.md."""

from collections import defaultdict
from math import fsum

from statseye.any_sport import DAY, names

from .strength import adjusted
from .tour_dates import Baseline, run_study


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.credits = defaultdict(list)
        self.last_played = {}

    def leaders(self, at):
        pool = {
            t: self._tour.elo[t]
            for t, previous in self.last_played.items()
            if 0 < at - previous <= 60 * DAY and self._tour.elo[t] > 0
        }
        return {t for t, e in pool.items() if sum(other >= e for other in pool.values()) <= 32}

    def learn_day(self, games):
        if self._tour is None:
            return super().learn_day(games)
        at = games[0].contest.at
        leaders = self.leaders(at)
        matches = [names(g.contest) for g in games]
        counts = [sum(t in leaders for t in pair) for pair in matches]
        total = sum(counts)
        super().learn_day(games)
        for pair, count in zip(matches, counts, strict=True):
            fraction = (total - count) / max(1, 2 * len(matches) - 2)
            for t in pair:
                if t not in self.last_played or at - self.last_played[t] > 4 * DAY:
                    self.credits[t].append((at, fraction))
        self.last_played.update((t, at) for pair in matches for t in pair)

    def average(self, player, at):
        values = [x for time, x in self.credits.get(player, ()) if 0 < at - time <= 60 * DAY]
        return fsum(values) / (3 + len(values))

    def components(self, game):
        q, a, p = super().components(game)
        h, v = names(game)
        n = min(self.counts[h], self.counts[v])
        if self._tour is None or not game.neutral or not n:
            return q, a, p
        gap = self.average(h, game.at) - self.average(v, game.at)
        return q, a, adjusted(p, max(-0.15, min(0.15, 1.5 * gap * 40 / (40 + n))))


if __name__ == "__main__":
    run_study(__file__, __doc__, Trial, [False, False], months=(7, 3, 5, 9))
