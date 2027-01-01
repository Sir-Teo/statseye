"""Compare season records with the existing baseball blend. See baseball_records.md."""

from collections import Counter
from math import exp, log

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .close import replay, run
from .paired import VerifyTrial
from .rematches import SPLIT
from .sports import VERSIONS, inputs

Baseline, Current = VERSIONS["v25"]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.seasons = []
        self.count = Counter()
        self.wins = Counter()
        self.venue = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        for result in games:
            c = result.contest
            if not self.seasons or self.seasons[-1] != c.season:
                self.seasons.append(c.season)
            sign = (result.margin > 0) - (result.margin < 0)
            for name, side in zip(any_sport.names(c), (1, -1), strict=True):
                key = (c.season, name)
                self.count[key] += 1
                self.wins[key] += side * sign
                if not c.neutral:
                    self.venue[key] += side

    def rate(self, name, season):
        earlier = (
            self.seasons[-2:] if self.seasons[-1:] == [season] else [*self.seasons[-1:], season]
        )

        def value(counts):
            return sum(counts[s, name] * (1 if s == season else 1 / 3) for s in earlier)

        n = value(self.count)
        if n:
            return (value(self.wins) - 0.08 * value(self.venue)) / (60 + n)
        return None

    def components(self, game):
        q, a, old = super().components(game)
        h, v = (self.rate(name, game.season) for name in any_sport.names(game))
        if h is None or v is None:
            return q, a, old
        target = 2 * (h - v) + (0 if game.neutral else 0.16)
        z = log(old.home / old.away)
        shift = _clip(0.25 * (target - z), min(0.20, abs(z) / 2))
        if not shift:
            return q, a, old
        win = old.home / (old.home + old.away * exp(-shift))
        new = Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))
        if any((x == max(old)) != (y == max(new)) for x, y in zip(old, new, strict=True)):
            return q, a, old
        return q, a, new


class Verified(VerifyTrial, Current):
    trial = Trial


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("mlb", cutoff if restart else first, last)
    return replay(seasons, cutoff, restart, models=(Baseline, Verified), limit=0.20)


if __name__ == "__main__":
    run(evaluate, __file__, expected=True, preserve_picks=True, description=__doc__)
