"""Estimate handball draws using the final conditional win odds. See handball_balance.md."""

from math import fsum

from statseye.adaptive import Chances

from . import rare_draws
from .handball_draws import control
from .sports import VERSIONS

Baseline = VERSIONS["v44"][1]


def exposure(p):
    return 1 - 0.65 * ((p.home - p.away) / (p.home + p.away)) ** 2


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "handball" and self._mix.draw_mode == "auto"
        self.weight = 0.0
        self.ties = 0

    def learn_day(self, games):
        weights = []
        if self.enabled and self.prior >= 2 and self.prior > self.draws:
            for g in games:
                weights.append(exposure(super().components(g.contest)[2]))
        super().learn_day(games)
        if weights:
            self.weight += fsum(weights)
            self.ties += sum(g.margin == 0 for g in games)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            not self.enabled
            or not self.draws
            or game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or not min(self._match(game).seen)
        ):
            return q, a, p
        target = exposure(p) * (self.ties + 44) / (self.weight + 400)
        change = min(0.025, (1 / 3 - p.draw) / 2, max(-0.025, -p.draw / 2, (target - p.draw) / 4))
        draw = p.draw + change
        factor = (1 - draw) / (p.home + p.away)
        return q, a, Chances(p.home * factor, draw, p.away * factor)


if __name__ == "__main__":
    rare_draws.run(
        (Baseline, Trial), __file__, [True, False], __doc__, league="hbl", control=control
    )
