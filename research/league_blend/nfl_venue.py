"""Test differences in home and road game totals. See nfl_venue.md."""

from math import log

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import nfl_form
from .sports import VERSIONS
from .strength import adjusted
from .venue_scores import VenueScores

Baseline = VERSIONS["v43"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "american-football" and self._mix.draw_mode == "auto"
        self.points = VenueScores(totals=True) if enabled else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.points is not None:
            self.points.learn_day(games)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if (
            self.points is None
            or game.neutral
            or not scale
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
        ):
            return q, a, p
        teams = names(game)
        if any((game.season, t) not in self.points.recent for t in teams):
            return q, a, p
        diff = sum(self.points.difference(game, t)[1] for t in teams)
        fade = min(1, abs(log(p.home / p.away)) / 0.40)
        return q, a, adjusted(p, _clip(0.05 * diff / scale, 0.15) * fade)


if __name__ == "__main__":
    nfl_form.run(
        (Baseline, Trial),
        __file__,
        __doc__,
        expected=[False] * 3,
        slopes=True,
        version="v43",
        previous="nfl_experience.csv",
    )
