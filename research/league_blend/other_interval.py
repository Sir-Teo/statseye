"""Compare winner estimates by time between games for Other. See other_interval.md."""

from collections import defaultdict
from functools import partial
from math import copysign, fsum, log

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from . import other_schedule
from .sports import VERSIONS

Baseline = VERSIONS["v54"][1]
BANKS = {**other_schedule.BANKS, "interval_holdout": range(25200, 25584)}


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.dates = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._other_schedule is not None:
            for result in games:
                c = result.contest
                for name in names(c):
                    self.dates[c.season, name].append(c.at)

    def offset(self, game, p):
        if self._other_schedule is None or game.neutral or not self._adaptive._scale:
            return 0.0
        h, a = names(game)
        dates = [self.dates.get((game.season, t), ()) for t in (h, a)]
        count = min(map(len, dates))
        if not count:
            return 0.0
        gap = min((game.at - d[-1]) / DAY for d in dates)
        if gap <= 0:
            return 0.0
        records = self._other_schedule.records

        def total(t):
            rec = records[t]
            return 3 * rec.margin / self._adaptive._scale - 0.4 * rec.venue

        def rating(t):
            opponents = records[t].opponents
            correction = fsum(n * total(o) / (4 + self.counts[o]) for o, n in opponents.items())
            recent = self._mix.recent.get(t)
            x = recent.before(game) if recent else 0.0
            excess = copysign(max(0, abs(x) - 1.25), x)
            return (total(t) + correction) / (4 + self.counts[t]) + 0.6 * excess

        z = log(p.home / p.away)
        target = 0.4 + rating(h) - rating(a)
        d = min(1, gap / 14)
        weight = 100 / (400 + self.prior) * d * min(1, min(self.counts[h], self.counts[a]) / 5)
        shift = weight * min(1, count / 3) * (0.3 * (1 - d) + 1.5 * d * (target - z))
        allow = (
            count >= 3 and gap >= 7 and all(game.at - ds[0] >= 10 * DAY * len(ds) for ds in dates)
        )
        return _clip(shift, 0.25 if allow else min(0.25, abs(z) / 2))


if __name__ == "__main__":
    other_schedule.run(
        __file__,
        __doc__,
        replay=partial(other_schedule.evaluate, trial=Trial, verified=Trial),
        expected_failed=("restart", "pooled"),
        samples=BANKS,
        baseline="v54",
        control="v50",
        previous_file="other_history.csv",
        offset=7,
    )
