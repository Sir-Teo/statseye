"""Test final winner odds for AFL draws. See afl_draw_odds.md."""

from statseye.adaptive import Chances

from . import rare_draws
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v26"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "australian-football" and self._mix.draw_mode == "auto"

    def components(self, game):
        q, a, p = super().components(game)
        m = self._match(game)
        if not self.enabled or not min(m.seen) or p.draw >= 1 / 3:
            return q, a, p
        _, _, w = self._mix._project(m)
        shape = (1 - 0.65 * (2 * w - 1) ** 2) * (self._mix.games + 32) / (self._mix.balance + 32)
        old = min(0.99, (m.draws + 0.32) / (m.prior + 32) * shape)
        new = min(0.99, (m.draws + 4) / (m.prior + 400) * shape)
        pooled = p.draw + 32 / (32 + m.draws) * (new - old)
        win = p.home / (p.home + p.away)
        draw = 0.75 * pooled + 0.25 * 0.012 * 4 * win * (1 - win)
        if draw >= 1 / 3:
            return q, a, p
        return q, a, Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    rare_draws.run((Baseline, Verified), __file__, [True, True], __doc__)
