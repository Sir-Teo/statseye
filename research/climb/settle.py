"""W629, design: where a side falls back to between seasons, and how unsure a newcomer is.

``centre``: a side that came later falls back towards what newcomers are, not to the average.
``wide``: the doubt about a newcomer is a number of its own, searched with how strong it is.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import NEWCOMER, _search, fit, surprise
from statseye.skill import Skill

from . import arrivals, entrants, level

KEPT = Path(".data/climb/settle.json")


class Settled(Skill):
    """The filter with the two changes, given as ``pull`` (0 to 1) and ``wide`` (times the doubt)."""

    pull, wide = 0.0, 1.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.centre = {}

    def _start(self, name):
        kind, new, var = super()._start(name)
        if new and name not in self._aside and name.startswith("team:"):
            var *= self.wide**2
        return kind, new, var

    def _add(self, name, kind, mean, var=None):
        if mean and name.startswith("team:"):
            self.centre[name] = mean
        return super()._add(name, kind, mean, var)

    def move(self, at, season):
        turned = self.season is not None and season != self.season
        super().move(at, season)
        if turned and self.pull:
            for name, c in self.centre.items():
                i = self.index[name]
                self._mean[i] += self.pull * (1 - self._kind[i, 2]) * c


def replay(games, s, pull, wide):
    kept, adapt.Skill = adapt.Skill, type("S", (Settled,), dict(pull=pull, wide=wide))
    try:
        return adapt.replay(games, s)[0]
    finally:
        adapt.Skill = kept


def placed(games, s, pull, free, warm=0.2):
    skip, k = int(warm * len(games)), s.kinds["team"]

    def count(at):
        x = replace(s, kinds={"team": replace(k, new=k.sd * NEWCOMER * at[0])})
        w = float(np.exp(0.5 * at[1])) if free else 1.0
        return sum(surprise(g, f) for g, f in replay(games, x, pull, w)[skip:]) + sum(v * v for v in at) / 2, (x, w)

    return _search(count, [1.0, 1.0] if free else [1.0], 0.1, 12)[1][1]


WAYS = {"centre": (1.0, False), "half": (0.5, False), "wide": (0.0, True), "both": (1.0, True)}


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s = fit(part[:size], home="cricket" not in sport).settings
    base = float(np.mean([surprise(g, f) for g, f in adapt.replay(part, s)[0][size:]]))
    bare, out = replace(s, kinds={"team": replace(s.kinds["team"], new=0.0)}), {}
    for w, (pull, free) in WAYS.items():
        x, wide = placed(part[:size], bare, pull, free)
        out[w] = float(np.mean([surprise(g, f) for g, f in replay(part, x, pull, wide)[size:]])) - base
        out["times " + w] = wide
    return dict(sport=sport, size=size, base=base, **out)


if __name__ == "__main__":
    todo = entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(todo, key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>8}" for w in WAYS), "  times")
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, w):8.1f}" for w in WAYS), f"{cell(k, 'times both'):7.2f}")
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, w) for k in names]):8.1f}" for w in WAYS))
    for z in level.SIZES:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, w, (z,)) for k in names]):8.1f}" for w in WAYS))
