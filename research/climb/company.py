"""W633, design: a side is known by the company it keeps.

``rest``: between seasons a side falls back towards the level of those it met, not of the field.
``meet``: a side never seen starts nearer the level of the one it is about to meet.
Each is one number, nought for the filter as it is, searched together with how strong a newcomer is.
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

KEPT = Path(".data/climb/company.json")
FEW = 5
"""Games against others at which half of what they say is taken."""


class Kept(Skill):
    rest = meet = 0.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.met, self.facing = {}, {}

    def _design(self, game):
        (h,), (a,) = game.home, game.away
        self.facing = {x: float(self._mean[self.index[y]]) for x, y in ((h, a), (a, h)) if y in self.index}
        return super()._design(game)

    def _start(self, name):
        kind, new, var = super()._start(name)
        return kind, new + self.meet * self.facing.get(name, 0.0), var

    def learn(self, game, *a, **k):
        super().learn(game, *a, **k)
        (h,), (a,) = game.home, game.away
        self.met.setdefault(h, []).append(a)
        self.met.setdefault(a, []).append(h)

    def move(self, at, season):
        to = {}
        if self.rest and self.season is not None and season != self.season:
            for name, others in self.met.items():
                n = len(others)
                to[name] = self.rest * n / (n + FEW) * sum(self._mean[self.index[o]] for o in others) / n
            self.met = {}
        super().move(at, season)
        for name, x in to.items():
            i = self.index[name]
            self._mean[i] += (1 - self._kind[i, 2]) * x


def replay(games, s, rest, meet):
    if not rest and not meet:
        return adapt.replay(games, s)[0]
    kept, adapt.Skill = adapt.Skill, type("K", (Kept,), dict(rest=rest, meet=meet))
    try:
        return adapt.replay(games, s)[0]
    finally:
        adapt.Skill = kept


WAYS = {"rest": (1, 0), "meet": (0, 1), "both": (1, 1)}


def placed(games, s, way, warm=0.2):
    skip, k = int(warm * len(games)), s.kinds["team"]

    def count(at):
        at = [*at[:1], *(max(0.0, v) for v in at[1:])]
        x = replace(s, kinds={"team": replace(k, new=k.sd * NEWCOMER * at[0])})
        more = iter(at[1:])
        two = [next(more) if on else 0.0 for on in way]
        return sum(surprise(g, f) for g, f in replay(games, x, *two)[skip:]) + sum(v * v for v in at) / 2, (x, *two)

    return _search(count, [1.0] + [0.5] * sum(way), 0.1, 12)[1][1]


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s = fit(part[:size], home="cricket" not in sport).settings
    base = float(np.mean([surprise(g, f) for g, f in adapt.replay(part, s)[0][size:]]))
    bare, out = replace(s, kinds={"team": replace(s.kinds["team"], new=0.0)}), {}
    for w, way in WAYS.items():
        got = placed(part[:size], bare, way)
        out[w] = float(np.mean([surprise(g, f) for g, f in replay(part, *got)[size:]])) - base
        out["at " + w] = got[1:]
    return dict(sport=sport, size=size, base=base, carry=s.kinds["team"].carry, **out)


if __name__ == "__main__":
    todo = entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
    todo = [j for j in todo if j[1] <= 2500]
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(todo, key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, f, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [f(r) for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>8}" for w in WAYS), "   carry    rest    meet")
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, lambda r, w=w: r[w]):8.1f}" for w in WAYS),
              *(f"{cell(k, f):7.2f}" for f in (lambda r: r["carry"], lambda r: r["at rest"][0], lambda r: r["at meet"][1])))
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, lambda r, w=w: r[w]) for k in names]):8.1f}" for w in WAYS))
    for z in level.SIZES[:5]:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, lambda r, w=w: r[w], (z,)) for k in names]):8.1f}" for w in WAYS))
