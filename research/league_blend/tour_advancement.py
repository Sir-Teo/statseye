"""Check other wins by recent tennis opponents. See tour_advancement.md."""

from collections import defaultdict

from statseye.any_sport import DAY, names

from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.meetings = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is None:
            return
        for game in games:
            h, a = names(game.contest)
            at = game.contest.at
            self.meetings[h].append((at, a, game.margin > 0))
            self.meetings[a].append((at, h, game.margin < 0))

    def other_win(self, opponent, meeting, at):
        """Scan reported dates for another winning date in the run containing meeting."""
        last = None
        related = won = False
        for when, _, win in self.meetings.get(opponent, ()):
            if when >= at:
                break
            if last is not None and when - last > 4 * DAY:
                if related:
                    return won
                won = False
            related = related or when == meeting
            won = won or (win and when != meeting)
            last = when
        return related and won

    def rate(self, player, at):
        credits = [
            self.other_win(opponent, when, at)
            for when, opponent, _ in self.meetings.get(player, ())
            if 0 < at - when <= 60 * DAY
        ]
        return sum(credits) / (2 + len(credits))

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral:
            return q, a, p
        seen = min(self.counts[t] for t in names(game))
        if not seen:
            return q, a, p
        h, v = (self.rate(t, game.at) for t in names(game))
        return q, a, adjusted(p, 0.15 * (h - v) * 20 / (20 + seen))


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [False, False],
        months=(7, 3, 5, 9),
        baseline=Baseline,
        control="v51",
        previous="tour_exits.csv",
    )
