"""Tennis confidence after facing first-time opponents. See tour_field.md."""

from math import log

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _chance

from .field import OpponentHistory
from .paired import VerifyTrial
from .sports import VERSIONS
from .tour_records import run_study

Baseline, Current = VERSIONS["v28"]


class Trial(OpponentHistory, Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        if not game.neutral or p.draw >= 1 / 3 or not min(self._match(game).seen):
            return q, a, p
        home, away = names(game)
        z = log(p.home / p.away)
        difference = self.fraction(away, game.at) - self.fraction(home, game.at)
        shift = 0.15 * difference * min(1, abs(z) / 0.30)
        if not shift:
            return q, a, p
        win = _chance(z + shift)
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    run_study(
        __file__, __doc__, Verified, version="v28", control="v27", previous="tour_records.csv"
    )
