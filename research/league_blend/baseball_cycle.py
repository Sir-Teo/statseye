"""Test large baseball margins five games and six days earlier. See baseball_cycle.md."""

from collections import defaultdict
from functools import partial
from math import exp

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from .baseball_load import control
from .close import run
from .paired import adjustment_slopes, changed_picks
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels

Baseline = VERSIONS["v33"][1]


class Trial(Baseline):
    def __init__(self, *, signals=None, **options):
        super().__init__(**options)
        self.signals = signals
        self.history = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            home, away = names(c)
            self.history[c.season, home].append((c.at, g.margin))
            self.history[c.season, away].append((c.at, -g.margin))

    def signal(self, team, game):
        past = self.history.get((game.season, team), ())
        # Count games, including both legs of a doubleheader, without using
        # their within-date order to select a particular margin.
        then = game.at - 6 * DAY
        if sum(then < at < game.at for at, _ in past) != 4:
            return 0
        margins = [m for at, m in past if at == then]
        if len(margins) != 1 or abs(margins[0]) < self._adaptive._scale:
            return 0
        return (margins[0] > 0) - (margins[0] < 0)

    def components(self, game):
        q, a, p = super().components(game)
        change = 0
        if self._baseball is not None and min(self._match(game).seen):
            h, v = (self.signal(t, game) for t in names(game))
            change = h - v
        if self.signals is not None:
            self.signals.append(change)
        if not change:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-0.02 * change))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    signals = []
    models = (Baseline, partial(Trial, signals=signals))
    p, y, years = paired_models(sport, seasons, cutoff, restart, *models, check_inputs=True)
    difference = np.asarray(signals)
    z = np.log(p[:, :, 0] / p[:, :, 2])
    if len(difference) != len(y) or not np.allclose(
        z[:, 1] - z[:, 0], 0.02 * difference, atol=1e-12, rtol=0
    ):
        raise ValueError("Unexpected change in baseball odds")
    values = scores(p, y)
    history = "restart" if restart else "continuous"
    print(key, history, "mean slopes", *adjustment_slopes(p, y).mean(0), flush=True)
    for n in (1, 2):
        mask = abs(difference) == n
        index = np.where(difference[mask] > 0, 0, 2)
        expected = p[mask][np.arange(len(index)), :, index].sum(0)
        old, new = values[mask].sum(0)
        print(
            key,
            history,
            n,
            "affected",
            mask.sum(),
            "wins",
            (index == y[mask]).sum(),
            "expected",
            *expected,
            "total changes",
            *(new - old),
            flush=True,
        )
    return values, years, form_labels(seasons, cutoff, restart), changed_picks(p)


if __name__ == "__main__":
    run(evaluate, __file__, expected=False, control=control, description=__doc__)
