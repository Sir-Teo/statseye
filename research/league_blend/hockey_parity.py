"""Test NHL draw estimates using odd goal totals. See hockey_parity.md."""

from collections import Counter
from math import sqrt

from statseye.adaptive import Chances

from . import hockey_close, hockey_split
from .sports import VERSIONS

Baseline = VERSIONS["v50"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey" and self._mix.draw_mode == "auto"
        self.wins = Counter()
        self.odd = Counter()
        self.fractional = set()
        self.seasons = []

    def learn_day(self, games):
        super().learn_day(games)
        if not self.enabled:
            return
        for g in games:
            season = g.contest.season
            if not self.seasons or self.seasons[-1] != season:
                self.seasons.append(season)
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            if g.total % 1 or g.margin % 1 or g.total % 2 != g.margin % 2:
                self.fractional.add(season)
            if g.margin:
                self.wins[season] += 1
                self.odd[season] += g.total % 2

    def components(self, game):
        q, a, p = super().components(game)
        scoring = self._match(game).hockey_scoring
        if not self.enabled or not scoring or p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            return q, a, p
        season = game.season
        previous = next((s for s in reversed(self.seasons) if s != season), None)
        wins = self.wins[season] + self.wins[previous] / 2
        if not wins or self.fractional.intersection((season, previous)):
            return q, a, p
        odd = self.odd[season] + self.odd[previous] / 2
        rate = min(1 / 3, 0.16 * sqrt(6 * (scoring.games + 10) / (scoring.goals + 60)))
        excess = (odd - wins * 0.5 / (1 - rate)) / (wins + 200)
        gap = (p.home - p.away) / (p.home + p.away)
        target = max(0, rate - 0.75 * excess) * (1 - 0.30 * gap**2) / sqrt(scoring.relative)
        move = 0.10 * (target - p.draw)
        revised = p.draw + max(-0.025, min(0.025, (1 / 3 - p.draw) / 2, move))
        factor = (1 - revised) / (p.home + p.away)
        return q, a, Chances(p.home * factor, revised, p.away * factor)


if __name__ == "__main__":
    hockey_split.run(
        (Baseline, Trial),
        __file__,
        __doc__,
        after_tie=True,
        check_control=hockey_close.check_control,
        expected_failures=(("primary", True),),
    )
