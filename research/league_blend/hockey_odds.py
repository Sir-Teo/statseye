"""Test final winner odds after a tie in ice hockey. See hockey_odds.md."""

from statseye.adaptive import Chances

from . import hockey_split
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v27"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey" and self._mix.draw_mode == "auto"

    def components(self, game):
        q, a, p = super().components(game)
        if not self.enabled or not self.draws or p.draw >= 1 / 3 or not min(self._match(game).seen):
            return q, a, p
        win = p.home / (p.home + p.away)
        target = 0.16 * (1 - 0.65 * (2 * win - 1) ** 2)
        weight = 0.4 * min(1, 10 * self.draws / self.prior) * 400 / (400 + self.prior)
        draw = p.draw + weight * (target - p.draw)
        return q, a, Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    hockey_split.run((Baseline, Verified), __file__, __doc__, after_tie=True)
