"""Count recent Friday wins in Australian football and Monday wins in the NFL."""

from collections import defaultdict
from datetime import UTC, datetime
from math import log

from statseye.any_sport import names

from .paired import VerifyTrial
from .sports import VERSIONS
from .strength import adjusted

Baseline, Current = VERSIONS["v52"]
WEEKDAYS = {"australian-football": 4, "american-football": 0}


def recent(dates):
    """Share the last available slots evenly across a split date."""
    left = 3
    wins = 0.0
    for games in reversed(dates):
        wins += sum(games) * min(left, len(games)) / len(games)
        left -= len(games)
        if left <= 0:
            break
    return wins


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        self.weekday = WEEKDAYS.get(sport) if options.get("draws", "auto") == "auto" else None
        self.history = defaultdict(list)
        super().__init__(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        if self.weekday is None:
            return
        batch = defaultdict(list)
        for result in games:
            c = result.contest
            counted = datetime.fromtimestamp(c.at, UTC).weekday() == self.weekday
            for team, sign in zip(names(c), (1, -1), strict=True):
                batch[c.season, team].append(counted and sign * result.margin > 0)
        for key, values in batch.items():
            self.history[key].append(values)

    def components(self, game):
        q, a, p = super().components(game)
        h, v = (self.history.get((game.season, t)) for t in names(game))
        if not h or not v:
            return q, a, p
        shift = 0.05 * (recent(h) - recent(v))
        if self.weekday == 0:
            if p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
                return q, a, p
            shift *= min(1, abs(log(p.home / p.away)) / 0.40)
        return q, a, adjusted(p, shift)


class VerifiedNFL(VerifyTrial, Current):
    trial = Trial
