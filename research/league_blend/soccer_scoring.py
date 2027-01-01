"""Test the favorite's goal scoring as a draw predictor. See soccer_scoring.md."""

from collections import defaultdict

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _clip

from .draw_edge import draw_scores
from .paired import loss_slopes
from .soccer_curve import run
from .sports import VERSIONS

Baseline = VERSIONS["v50"][1]


class Scoring:
    def __init__(self):
        self.season = None
        self.current = defaultdict(list)
        self.previous = {}

    def learn_day(self, games):
        for g in games:
            game = g.contest
            if self.season != game.season:
                self.previous, self.current = self.current, defaultdict(list)
                self.season = game.season
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            h, a = names(game)
            self.current[None].append(g.total / 2)
            self.current[h].append((g.total + g.margin) / 2)
            self.current[a].append((g.total - g.margin) / 2)

    def rates(self, game):
        same = self.season == game.season
        previous = self.previous if same else self.current

        def counts(team):
            now = self.current.get(team, ()) if same else ()
            earlier = previous.get(team, ())
            return len(now) + len(earlier) / 2, sum(now) + sum(earlier) / 2

        matches, goals = counts(None)
        if goals < 1e-140:
            return None

        def ratio(team):
            n, scored = counts(team)
            return (scored / (goals / matches) + 20) / (n + 20)

        h, a = names(game)
        return ratio(h), ratio(a)


def adjust(p, rates):
    if rates is None or p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
        return p
    home, away = rates
    w = p.home / (p.home + p.away)
    shift = 0.02 * (1 - (w * home + (1 - w) * away))
    draw = p.draw + min(_clip(shift, min(0.025, p.draw / 4)), (1 / 3 - p.draw) / 2)
    if draw == p.draw:
        return p
    ratio = (1 - draw) / (p.home + p.away)
    return Chances(p.home * ratio, draw, p.away * ratio)


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.scoring = Scoring() if sport == "soccer" and options.get("draws") != "never" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.scoring is not None:
            self.scoring.learn_day(games)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self.scoring is None
            or game.neutral
            or not self.draws
            or not min(self._match(game).seen)
        ):
            return q, a, p
        return q, a, adjust(p, self.scoring.rates(game))


def ramp_slopes(pair, y, prior):
    """Initial loss slopes when trial weight rises linearly up to each cutoff."""
    d = pair[:, :, 1]
    draw_slope = 2 * (d[:, 0] - (y == 1)) * (d[:, 1] - d[:, 0])
    slopes = np.column_stack((loss_slopes(pair, y), draw_slope))
    weights = np.minimum(1.0, prior[:, None] / np.arange(1, 100))
    return weights.T @ slopes / len(prior)


def early_history(records):
    """Match the first season of each transfer division across both replays."""
    starts = {key: (p, y, n) for _, restart, key, p, y, n in records if restart}
    common, later = [], []
    for group, restart, key, p, y, n in records:
        if restart:
            continue
        before, outcomes, prior = starts[key]
        end = int((n < 100).sum())
        if end:
            if group != "transfer" or not np.all(n[:end] < 100):
                raise ValueError("Unexpected opening sample")
            for a, b in ((p, before), (y, outcomes), (n, prior)):
                np.testing.assert_array_equal(a[:end], b[:end])
            common.append((p[:end], y[:end], n[:end]))
        mask = (prior < 100) & (np.arange(len(prior)) >= end)
        later.append((before[mask], outcomes[mask], prior[mask]))
    for label, rows in [("Shared openings", common), ("Other restarts", later)]:
        p, y, n = (np.concatenate(col) for col in zip(*rows, strict=True))
        changes = np.diff(draw_scores(p, y), axis=1)[:, 0, [0, 1, 3]]
        print(label, len(y), changes.mean(0))
        bounds = ramp_slopes(p, y, n)
        print("Minimum and maximum ramp slopes", bounds.min(0), bounds.max(0))
        if rows is common and (len(y) != 1925 or bounds[:, 1].min() <= 0):
            raise ValueError("Opening sample or log loss bound changed")
        if rows is later and (len(y) != 9403 or changes.mean(0).max() >= 0):
            raise ValueError("Other restart results changed")


if __name__ == "__main__":
    expected = [("2-99", "continuous", score) for score in ("half_brier", "log_loss", "draw_brier")]
    run(
        (Baseline, Trial),
        __file__,
        __doc__,
        expected=expected,
        control="soccer_spread.csv",
        diagnostic=early_history,
    )
