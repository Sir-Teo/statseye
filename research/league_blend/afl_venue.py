"""Check home advantage inferred from earlier AFL margins. See afl_venue.md."""

from collections import defaultdict
from math import fsum, log

from statseye.any_sport import names

from .afl_shared import run
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.venues = defaultdict(list) if enabled else None

    def learn_day(self, games):
        batch = []
        if self.venues is not None:
            for result in games:
                game = result.contest
                if game.neutral:
                    continue
                expected = 0.0
                if self.prior >= 2 and self.prior > self.draws:
                    q = super().components(game)[0]
                    expected = 0.5 * log(q.home / q.away)
                for role, team in enumerate(names(game)):
                    batch.append((team, (role, result.margin, expected)))
        super().learn_day(games)
        for team, row in batch:
            self.venues[team].append(row)

    def effect(self, team, scale):
        # Keep both margins and expectations in the host's orientation.
        groups = [[], []]
        for role, margin, expected in self.venues.get(team, ()):
            groups[role].append(margin / scale - expected)
        h, a = map(len, groups)
        if not h or not a:
            return 0.0
        balanced = 4 * h * a / (h + a)
        average = (fsum(groups[0]) / h + fsum(groups[1]) / a) / 2
        return average * balanced / (60 + balanced)

    def shift(self, game):
        scale = self._adaptive._scale
        if self.venues is None or game.neutral or not scale or not min(self._match(game).seen):
            return 0.0
        shift = 0.4 * sum(self.effect(t, scale) for t in names(game))
        return max(-0.15, min(0.15, shift))

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, adjusted(p, self.shift(game))


if __name__ == "__main__":
    run(__file__, __doc__, (Baseline, Trial), limit=0.15, expected=[False, True])
