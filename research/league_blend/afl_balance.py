"""Check AFL confidence using earlier home and away counts. See afl_balance.md."""

from collections import Counter
from math import copysign, log

from statseye.any_sport import names
from statseye.league_blend import _clip

from .afl_shared import run
from .paired import VerifyTrial
from .sports import VERSIONS
from .strength import adjusted

Baseline, Current = VERSIONS["v55"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.home_counts = Counter()
        self.away_counts = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if self.enabled:
            for g in games:
                c = g.contest
                if not c.neutral:
                    home, away = names(c)
                    self.home_counts[c.season, home] += 1
                    self.away_counts[c.season, away] += 1

    def components(self, game):
        q, a, p = super().components(game)
        if not self.enabled or game.neutral or p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            return q, a, p
        balance = 0.0
        for team in names(game):
            key = (game.season, team)
            h, v = self.home_counts[key], self.away_counts[key]
            if h + v == 0:
                return q, a, p
            balance += (h - v) / (4 + h + v)
        z = log(p.home / p.away)
        shift = _clip(copysign(0.2, z) * balance, min(0.15, abs(z) / 2))
        return q, a, adjusted(p, shift)


class Verified(VerifyTrial, Current):
    trial = Trial


def archive_scores():
    """Compare the AFL portion of the full archive directly with v54."""
    from research.entrants.sources import History

    from . import archive
    from .paired import Comparison
    from .sports import SEASONS, inputs

    first, _, last = SEASONS["afl"]
    sport, seasons = inputs("afl", first, last)
    rows = [row for year in sorted(seasons) for row in seasons[year]]
    history = History("original", "afl", sport, rows, set(seasons))
    groups = archive.aggregate(
        archive.compare(
            (history, restart), model_type=Verified, reference=Baseline, keep_favorites=True
        )
        for restart in (True, False)
    )
    results = Comparison()
    for label in archive.RELEASE:
        [(_, values)] = groups[label]
        results.add(label, label != "continuous", values[:, 2:])
    return results


if __name__ == "__main__":
    run(__file__, __doc__, (Baseline, Verified), limit=0.15, expected=[True, True], preserve=True)
