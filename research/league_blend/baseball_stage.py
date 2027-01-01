"""Test baseball confidence by season stage. See baseball_stage.md."""

from collections import Counter
from functools import partial
from math import exp, log

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .baseball_load import control
from .close import run
from .paired import adjustment_slopes, changed_picks
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels

Baseline = VERSIONS["v31"][1]


class Trial(Baseline):
    def __init__(self, *, counts=None, **options):
        super().__init__(**options)
        self.played = Counter()
        self.stages = counts

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            for team in any_sport.names(c):
                self.played[c.season, team] += 1

    def components(self, game):
        q, a, p = super().components(game)
        n = min(self.played[game.season, t] for t in any_sport.names(game))
        if self.stages is not None:
            self.stages.append(n)
        target = self._match(game).baseball_target
        if not n or target is None or 20 <= n <= 80:
            return q, a, p
        z = log(p.home / p.away)
        delta = -(1 - n / 20) * z if n < 20 else min(1, (n - 80) / 80) * (target - z)
        shift = _clip(0.25 * delta, min(0.20, abs(z) / 2))
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        new = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            return q, a, p
        return q, a, new


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    counts = []
    models = (Baseline, partial(Trial, counts=counts))
    p, y, years = paired_models(sport, seasons, cutoff, restart, *models, check_inputs=True)
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.20 + 1e-12).any():
        raise ValueError("Baseball shift exceeded limit")
    values = scores(p, y)
    n = np.asarray(counts)
    early, late = (n > 0) & (n < 20), n > 80
    delta = values[:, 1] - values[:, 0]
    if len(n) != len(values) or (p[~(early | late), 0] != p[~(early | late), 1]).any():
        raise ValueError("Change outside the two baseball stages")
    history = "restart" if restart else "continuous"
    slopes = adjustment_slopes(p, y)
    print(key, history, "mean slopes", *slopes.mean(0), flush=True)
    for label, mask in (("early", early), ("late", late)):
        print(key, history, label, mask.sum(), "total changes", *delta[mask].sum(0), flush=True)
        for year in np.unique(years):
            selected = mask & (years == year)
            if selected.any():
                print(
                    year,
                    history,
                    label,
                    selected.sum(),
                    "home forecast and actual",
                    p[selected, 0, 0].mean(),
                    (y[selected] == 0).mean(),
                    "total changes",
                    *delta[selected].sum(0),
                    flush=True,
                )
    return values, years, form_labels(seasons, cutoff, restart), changed_picks(p)


if __name__ == "__main__":
    run(
        evaluate,
        __file__,
        expected=False,
        preserve_picks=True,
        control=control,
        description=__doc__,
    )
