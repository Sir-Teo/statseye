"""Test stronger pooling after handball's first draw. See handball_draws.md."""

from statseye.adaptive import Chances

from . import handball_confidence, rare_draws
from .sports import VERSIONS

Baseline = VERSIONS["v32"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "handball" and self._mix.draw_mode == "auto"

    def components(self, game):
        quick, adaptive, p = super().components(game)
        if not self.enabled or not self.draws or p.draw >= 1 / 3:
            return quick, adaptive, p
        m = self._match(game)
        if not min(m.seen):
            return quick, adaptive, p
        _, _, w = self._mix._project(m)
        shape = (1 - 0.65 * (2 * w - 1) ** 2) * (self._mix.games + 32) / (self._mix.balance + 32)
        old = min(0.99, (m.draws + 2.24) / (m.prior + 32) * shape)
        new = min(0.99, (m.draws + 16) / (m.prior + 200) * shape)
        draw = p.draw + 32 / (32 + m.draws) * (new - old)
        if draw >= 1 / 3:
            return quick, adaptive, p
        win = p.home / (p.home + p.away)
        return quick, adaptive, Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))


def control(rows):
    handball_confidence.check_control([r for r in rows if r[0] not in ("before", "after")])


if __name__ == "__main__":
    rare_draws.run(
        (Baseline, Trial), __file__, [True, False], __doc__, league="hbl", control=control
    )
