"""Check recent tennis losses against common opponents. See tour_shared.md."""

from collections import defaultdict

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline = VERSIONS["v50"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.meetings = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is not None:
            for game in games:
                h, a = names(game.contest)
                at = game.contest.at
                self.meetings[h].append((at, a, game.margin < 0))
                self.meetings[a].append((at, h, game.margin > 0))

    def recent(self, player, at):
        history = defaultdict(list)
        for when, other, loss in self.meetings.get(player, ()):
            if 0 < at - when <= 60 * DAY:
                history[other].append(loss)
        return history

    @staticmethod
    def contrast(first, second):
        def rate(shared):
            games = [
                loss
                for opp, values in first.items()
                if (opp in second) == shared
                for loss in values
            ]
            return sum(games) / (4 + len(games))

        return rate(False) - rate(True)

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral or not min(self._match(game).seen):
            return q, a, p
        first, second = (self.recent(player, game.at) for player in names(game))
        diff = self.contrast(first, second) - self.contrast(second, first)
        return q, a, adjusted(p, _clip(0.20 * diff, 0.15))


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [False, False],
        months=(7, 3, 5, 9),
        baseline=Baseline,
        control="v48",
        previous="tour_follow.csv",
    )
