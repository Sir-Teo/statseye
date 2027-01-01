"""Test tennis confidence from earlier opponents' later records. See tour_follow.md."""

from collections import defaultdict
from math import fsum, log

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from .paired import VerifyTrial
from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline, Current = VERSIONS["v48"]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.matches = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is not None:
            for g in games:
                h, a = names(g.contest)
                value = (g.margin > 0) - (g.margin < 0)
                self.matches[h].append((g.contest.at, a, value))
                self.matches[a].append((g.contest.at, h, -value))

    def rate(self, player, at):
        values = []
        for d, rival, _ in self.matches.get(player, ()):
            if 0 < at - d <= 90 * DAY:
                results = [v for t, _, v in self.matches[rival] if d < t < at]
                values.append(sum(results) / (8 + len(results)))
        return fsum(values) / (2 + len(values))

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or not min(self.counts[t] for t in names(game))
        ):
            return q, a, p
        total = sum(self.rate(t, game.at) for t in names(game))
        shift = _clip(0.40 * total, 0.15) * _clip(log(p.home / p.away) / 0.30, 1)
        new = adjusted(p, shift)
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            raise ValueError("Tennis confidence changed a favorite")
        return q, a, new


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
        control="v47",
        previous="tour_runs.csv",
    )
