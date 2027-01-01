"""Test NFL confidence after short and long breaks. See nfl_breaks.md."""

from math import log

from statseye.any_sport import DAY, names

from . import nfl_form
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v39"][1]


def adjustment(p, home, away):
    def value(days):
        return int(days >= 11) - int(days <= 6)

    if p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
        return 0.0
    if any(gap is None or not 4 <= gap <= 16 for gap in (home, away)):
        return 0.0
    delta = 0.10 * (value(home) - value(away))
    return max(-0.15, min(0.15, delta)) * min(1.0, abs(log(p.home / p.away)) / 0.40)


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.played = {} if sport == "american-football" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.played is not None:
            for g in games:
                c = g.contest
                for name in names(c):
                    self.played[c.season, name] = c.at

    def components(self, game):
        q, a, p = super().components(game)
        if self.played is None:
            return q, a, p
        gaps = []
        for team in names(game):
            last = self.played.get((game.season, team))
            gaps.append(None if last is None else (game.at - last) / DAY)
        return q, a, adjusted(p, adjustment(p, *gaps))


if __name__ == "__main__":
    nfl_form.run(
        (Baseline, Trial),
        __file__,
        __doc__,
        expected=[False] * 3,
        slopes=True,
        version="v39",
        previous="nfl_experience.csv",
    )
