"""W630, design: a rout that was expected.

A margin is bent, so that a rout counts for less, and is then held against a gap in strength that
is not. A side expected to win by three scales, that does, is marked down for it. Two ways out:

``both``: the gap is bent like the margin, and a game whose end was never in doubt teaches less.
``news``: only what was not expected is bent.

``same`` is the filter as it is with the same further search, so that the search is not credited.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import exp, tanh
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import _search, fit, surprise
from statseye.skill import Skill

from . import arrivals, entrants, level

KEPT = Path(".data/climb/routs.json")
WAYS = ("same", "both", "news")


class Bent(Skill):
    """The filter for games with names and scores only, with the margin read in another way."""

    how = "both"

    def learn(self, game, margin, line=None, measures=None):
        s = self.settings
        if self.season is None or game.season == self.season or game.at > self.at:
            self.move(game.at, game.season)
        names, weights = self._design(game)
        mean, var, col = self._gap(names, weights, add=True)
        if s.ends and (s.band or margin):
            self._learn_ends(mean, max(var, 0.0), margin)
        x, slope = margin / s.scale, 1.0
        if self.how == "both":
            bent = tanh(mean / s.cap)
            slope = max(1e-3, 1 - bent * bent)
            off = s.cap * (tanh(x / s.cap) - bent)
        else:
            off = s.cap * tanh((x - mean) / s.cap)
        n, k = len(self.names), self._held
        gain = col * slope / (slope * slope * var + s.noise**2)
        self._mean[:n] += gain * off
        self._gain[k, :n], self._gain[k, n:] = gain, 0
        self._col[k, :n], self._col[k, n:] = col * slope, 0
        self._held += 1
        self.games += 1
        if self._held == 48:
            self._flush()


def replay(games, s, how):
    if how == "same":
        return adapt.replay(games, s)[0]
    kept, adapt.Skill = adapt.Skill, type("B", (Bent,), dict(how=how))
    try:
        return adapt.replay(games, s)[0]
    finally:
        adapt.Skill = kept


def tuned(games, s, how, warm=0.2):
    """From what ``fit`` found: the bend, how far apart sides are, the noise and the spread."""
    skip, k = int(warm * len(games)), s.kinds["team"]

    def count(at):
        a, b, c, d = (exp(0.35 * v) for v in at)
        x = replace(s, cap=s.cap * a, noise=s.noise * c, out=s.out * d, stray=s.stray * d, band=s.band * d,
                    kinds={"team": replace(k, sd=k.sd * b, drift=k.drift * b, new=k.new * b)})
        return sum(surprise(g, f) for g, f in replay(games, x, how)[skip:]) + sum(v * v for v in at) / 2, x

    return _search(count, [0.7] * 4, 0.1, 12)[1][1]


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s = fit(part[:size], home="cricket" not in sport).settings
    count = lambda x, how: float(np.mean([surprise(g, f) for g, f in replay(part, x, how)[size:]]))  # noqa: E731
    base, out = count(s, "same"), {}
    for how in WAYS:
        x = tuned(part[:size], s, how)
        out[how] = count(x, how) - base
        out["cap " + how] = x.cap
    return dict(sport=sport, size=size, base=base, cap=s.cap, **out)


if __name__ == "__main__":
    todo = entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
    todo = [j for j in todo if j[1] <= 2500]  # The longest take most of the time. They come later if earned.
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(todo, key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>8}" for w in WAYS), "     cap    both    news")
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, w):8.1f}" for w in WAYS),
              *(f"{cell(k, w):7.2f}" for w in ("cap", "cap both", "cap news")))
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, w) for k in names]):8.1f}" for w in WAYS))
    for z in level.SIZES[:5]:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, w, (z,)) for k in names]):8.1f}" for w in WAYS))
