"""Compare the first handball meeting with its forecast. See handball_rematches.md."""

from collections import defaultdict
from math import log

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, handball_expectations, strength
from .sports import SEASONS, VERSIONS, paired_models

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.meetings = defaultdict(list) if sport == "handball" else None

    def learn_day(self, games):
        batch = []
        if self.meetings is not None:
            for g in games:
                c = g.contest
                pair = names(c)
                expected = 0.0
                if self.prior >= 2 and self.prior > self.draws:
                    p = super().components(c)[2]
                    expected = 0.5 * log(p.home / p.away)
                batch.append(((c.season, frozenset(pair)), (pair, c.neutral, g.margin, expected)))
        super().learn_day(games)
        for key, meeting in batch:
            self.meetings[key].append(meeting)

    def shift(self, game):
        scale = self._adaptive._scale
        if self.meetings is None or game.neutral or not scale:
            return 0.0
        pair = names(game)
        earlier = self.meetings.get((game.season, frozenset(pair)), ())
        if len(earlier) != 1:
            return 0.0
        previous, neutral, margin, expected = earlier[0]
        if neutral or previous != pair[::-1]:
            return 0.0
        # The previous host is now away. Discount its unexpected advantage.
        return _clip(0.1 * (margin / scale - expected), 0.25)

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, strength.adjusted(p, self.shift(game))


def compare():
    """Match switched picks by fixture using the same controls as the study."""
    from .venue_picks import breakdown

    samples = []

    def evaluate(results, seasons, cutoff, restart):
        fixtures = []

        class Logged(Trial):
            def components(self, game):
                fixtures.append((game.season, game.at, game.event, *names(game)))
                return super().components(game)

        p, y, years = paired_models(
            "handball", seasons, cutoff, restart, Baseline, Logged, check_inputs=True
        )
        samples.append((fixtures, p, y))
        if not restart:
            rows = breakdown(*samples)
            for row in rows:
                print("Matched", *row)
            if cutoff == SEASONS["hbl"][1] and any(
                int(row[2]) for row in rows if row[1] != "this_history_only"
            ):
                raise ValueError("Expected different switched fixtures in the two histories")
        return handball_expectations.report(results, restart, p, y, years)

    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[True, False])


if __name__ == "__main__":
    compare()
