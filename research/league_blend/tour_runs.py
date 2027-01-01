"""Tennis wins over opponents with longer or shorter runs. See tour_runs.md."""

from collections import Counter, defaultdict

from statseye.any_sport import DAY, names

from .paired import VerifyTrial
from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline, Current = VERSIONS["v47"]


class RunHistory:
    """Compare pre-date run lengths on selected matches."""

    def include(self, margin):
        return margin > 0

    def __init__(self, **options):
        super().__init__(**options)
        self.runs = {}
        self.credits = defaultdict(list)

    def count(self, player, at):
        last = self.runs.get(player)
        return last[1] if last and 0 < at - last[0] <= 4 * DAY else 0

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is None:
            return
        at = games[0].contest.at
        appearances = Counter()
        for result in games:
            pair = names(result.contest)
            appearances.update(pair)
            h, a = pair
            difference = self.count(a, at) - self.count(h, at)
            edge = (difference > 0) - (difference < 0)
            if self.include(result.margin):
                self.credits[h].append((at, edge))
            if self.include(-result.margin):
                self.credits[a].append((at, -edge))
        for player, played in appearances.items():
            self.runs[player] = (at, self.count(player, at) + played)

    def rate(self, player, at):
        values = [v for t, v in self.credits.get(player, ()) if 0 < at - t <= 365 * DAY]
        return sum(values) / (len(values) + 2)

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral:
            return q, a, p
        home, away = names(game)
        seen = min(self.counts[home], self.counts[away])
        if not seen:
            return q, a, p
        gap = self.rate(home, game.at) - self.rate(away, game.at)
        return q, a, self.adjust(p, gap, seen)

    def adjust(self, p, gap, seen):
        return adjusted(p, max(-0.15, min(0.15, 0.25 * gap)))


class Trial(RunHistory, Baseline):
    pass


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [True, True],
        verified=Verified,
        months=(7, 3, 5, 9),
        baseline=Baseline,
        control="v46",
        previous="tour_frequency.csv",
    )
