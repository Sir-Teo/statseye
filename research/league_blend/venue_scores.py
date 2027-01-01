"""Recent home and away scoring for the two football trials."""

from collections import defaultdict, deque

from statseye.any_sport import names


class VenueScores:
    def __init__(self, *, totals):
        self.totals = totals
        # The third game identifies a date split by the two-game window.
        self.recent = defaultdict(lambda: deque(maxlen=3))

    def learn_day(self, games):
        for g in games:
            c = g.contest
            for team, role in zip(names(c), (1, -1), strict=True):
                value = None
                if not c.neutral and g.total is not None and abs(g.margin) <= g.total <= 1e140:
                    value = g.total if self.totals else (g.total + role * g.margin) / 2
                self.recent[c.season, team].append((c.at, role, value))

    def difference(self, game, team):
        """Return last role and home minus away points, or zeros for an unusable pair."""
        prior = self.recent.get((game.season, team), ())
        if len(prior) < 2:
            return 0, 0.0
        first, venue, x = prior[-2]
        last, recent, y = prior[-1]
        if first == last or (len(prior) > 2 and prior[-3][0] == first):
            return 0, 0.0
        if last >= game.at or venue == recent or x is None or y is None:
            return 0, 0.0
        return recent, recent * (y - x)
