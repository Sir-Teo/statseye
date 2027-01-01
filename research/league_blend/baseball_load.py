"""Check a two-day schedule adjustment for baseball. See baseball_load.md."""

import csv
from collections import defaultdict, deque
from functools import partial
from math import exp
from pathlib import Path

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .close import replay, run
from .rematches import SPLIT
from .sports import VERSIONS, inputs

Baseline = VERSIONS["v27"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.dates = defaultdict(deque)
        self.enabled = sport == "baseball"

    def learn_day(self, games):
        super().learn_day(games)
        for result in games:
            game = result.contest
            for name in any_sport.names(game):
                dates = self.dates[name]
                while dates and game.at - dates[0][0] > 7 * any_sport.DAY:
                    dates.popleft()
                dates.append((game.at, game.season))

    def workload(self, team, game):
        days = [
            (game.at - at) / any_sport.DAY
            for at, season in self.dates.get(team, ())
            if season == game.season and 0 < game.at - at <= 7 * any_sport.DAY
        ]
        return (days.count(1), days.count(2)) if days else None

    def components(self, game):
        q, a, p = super().components(game)
        home, away = (self.workload(name, game) for name in any_sport.names(game))
        if not self.enabled or home is None or away is None:
            return q, a, p
        change = _clip(0.08 * (away[0] - home[0]) + 0.04 * (away[1] - home[1]), 0.12)
        if not change:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-change))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class RecordedTrial(Trial):
    """Classify the scored games without changing either forecast."""

    def __init__(self, *, groups, **options):
        super().__init__(**options)
        self.groups = groups

    def components(self, game):
        q, a, p = super().components(game)
        h, v = (self.workload(name, game) for name in any_sport.names(game))
        group = "unchanged"
        if h and v and 2 * h[0] + h[1] != 2 * v[0] + v[1]:
            group = "multiple" if max(*h, *v) > 1 else "single"
        self.groups.append(group)
        return q, a, p


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("mlb", cutoff if restart else first, last)
    groups = []
    models = (Baseline, partial(RecordedTrial, groups=groups))
    result = replay(seasons, cutoff, restart, models=models, limit=0.12)
    values, _, swings, changed = result
    labels = np.asarray(groups)
    delta = values[:, 1] - values[:, 0]
    if len(labels) != len(values) or delta[labels == "unchanged"].any():
        raise ValueError("Unexpected change outside the two-day adjustment")
    history = "restart" if restart else "continuous"
    for name in ("multiple", "single"):
        for label, mask in (("all", labels == name), ("swing", (labels == name) & swings)):
            print(
                key,
                history,
                name,
                label,
                mask.sum(),
                "switches",
                changed[mask].sum(),
                "total changes",
                *delta[mask].sum(0),
                flush=True,
            )
    return result


def control(rows):
    with Path(__file__).with_name("baseball_records.csv").open(newline="") as f:
        for previous, current in zip(list(csv.reader(f))[1:], rows[1:], strict=True):
            if previous[:3] + previous[6:9] != current[:6]:
                raise ValueError("MLB control or coverage changed")


if __name__ == "__main__":
    run(evaluate, __file__, expected=False, control=control, description=__doc__)
