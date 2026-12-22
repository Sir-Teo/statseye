"""W624, design: how wide a draw is, found from the draws themselves.

The filter learns from margins alone, so the width of a draw and the spread that tells who wins
are only how its forecasts are read. They can be found after the rest, from forecasts kept.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from math import exp
from pathlib import Path

import numpy as np

from statseye.adapt import fit, replay, surprise

from . import kin, pace, relations

SIZES = (100, 200, 400, 1000, 2500, 6000)
KEPT = Path(".data/climb/level.json")


def seen(games, s, warm=0.2):
    return replay(games, s)[0][int(warm * len(games)):]


def read(told, s, by):
    """The forecasts as they would be with the band, and the spreads, moved by these factors."""
    band, out = by
    lo = 0.0
    for g, f in told:
        a = f.doubt**2
        lo += surprise(g, replace(f, level=f.level * band, close=(((s.out * out * s.scale) ** 2) + a) ** 0.5,
                                  spread=(((s.stray * out * s.scale) ** 2) + a) ** 0.5))
    return lo


def golden(count, lo=-1.0, hi=1.0, n=16):
    k = (5**0.5 - 1) / 2
    a, b = hi - k * (hi - lo), lo + k * (hi - lo)
    x, y = count(a), count(b)
    for _ in range(n):
        if x < y:
            hi, b, y = b, a, x
            a = hi - k * (hi - lo)
            x = count(a)
        else:
            lo, a, x = a, b, y
            b = lo + k * (hi - lo)
            y = count(b)
    return (lo + hi) / 2


def tuned(games, s, wide, bold, warm=0.2):
    """The band and the spread likeliest to give what came, each held back by its pull in logs."""
    told, x = seen(games, s, warm), [0.0, 0.0]
    for _ in range(4 if s.band and wide and bold else 1):
        if s.band and wide:
            x[0] = golden(lambda v: read(told, s, (exp(v), exp(x[1]))) + v * v / 2 / wide**2)
        if bold:
            x[1] = golden(lambda v: read(told, s, (exp(x[0]), exp(v))) + v * v / 2 / bold**2, -0.7, 0.7)
    return replace(s, band=s.band * exp(x[0]), out=s.out * exp(x[1]), stray=s.stray * exp(x[1]))


WAYS = {"band .1": (0.1, 0), "band .2": (0.2, 0), ".1 .05": (0.1, 0.05), ".1 .1": (0.1, 0.1), ".2 .1": (0.2, 0.1),
        ".2 .05": (0.2, 0.05), ".3 .1": (0.3, 0.1), "spread .05": (0, 0.05), "spread .1": (0, 0.1)}
OPEN = ["internationals", "women's internationals", *(f"soccer {k}" for k in kin.KNOWN["soccer"])]
SHUT = ["nba-old", "nfl", "nhl", "mlb", "wnba", "college-basketball", "college-football", "australian football",
        "women's college basketball"]


@lru_cache(2)
def games(name):
    if name in OPEN:
        return pace.load(name)[0]
    return relations.games(name) if name in relations.SPORTS else kin.games(name)


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after = what
    rows = games(sport)[at:at + size + after]
    s = fit(rows[:size]).settings

    def count(x):
        got = replay(rows, x)[0][size:]
        return float(np.mean([surprise(g, f) for g, f in got]))

    base = count(s)
    return dict(sport=sport, size=size, at=at, base=base,
                **{k: count(tuned(rows[:size], s, *v)) - base for k, v in WAYS.items()})


if __name__ == "__main__":
    jobs = []
    for k in OPEN + SHUT:
        n = len(games(k))
        for size in SIZES:
            after = min(1500, max(400, size))
            if n >= size + after:
                many = min(6, 1 + (n - size - after) // after)
                jobs += [(k, size, int((n - size - after) * i / max(1, many - 1)), after) for i in range(many)]
    print(len(jobs), "windows", flush=True)
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, jobs))
    KEPT.write_text(json.dumps(got))
    print(f"{'':27}", *(f"{z:>14}" for z in SIZES))
    for w in WAYS:
        for group, test in (("soccer leagues", lambda s: s.startswith("soccer")),
                            ("internationals", lambda s: s == "internationals"),
                            ("women's", lambda s: s == "women's internationals"),
                            ("no draws", lambda s: s in SHUT)):
            cells = []
            for z in SIZES:
                v = [r[w] for r in got if r["size"] == z and test(r["sport"])]
                cells.append(f"{1e4 * np.mean(v):+6.0f} ({np.mean(np.array(v) < 0):.0%})" if v else "")
            print(f"{w:11}{group:16}", *(f"{c:>14}" for c in cells))
    for k in SHUT:
        print(f"{k:27}", *(f"{1e4 * np.mean(v):+6.1f}" if (v := [r["spread .1"] for r in got if (
            r["sport"], r["size"]) == (k, z)]) else "     ." for z in SIZES))
