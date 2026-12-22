"""W629, design: what the dates alone say. Days since a side last played, and games in ten days.

Each is a factor whose worth the filter learns as it goes, from a first doubt that is given.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import log
from pathlib import Path

import numpy as np

from statseye.adapt import fit, replay, surprise

from . import arrivals, entrants, level

KEPT = Path(".data/climb/rested.json")
DAY = 86400
WAYS = {"days .03": dict(days=0.03), "days .06": dict(days=0.06), "busy .03": dict(busy=0.03),
        "tired .05": dict(tired=0.05), "all .03": dict(days=0.03, busy=0.03, tired=0.03)}


def dressed(games):
    """``days`` is the log of days off, up to ten; ``busy`` games in ten days; ``tired`` played yesterday."""
    before, out = {}, []
    for g in sorted(games, key=lambda g: (g.contest.at, g.contest.event)):
        at, told = g.contest.at, []
        for side in (g.contest.home, g.contest.away):
            past = before.setdefault(next(iter(side)), [])
            off = min(10.0, max(0.5, (at - past[-1]) / DAY)) if past else 10.0
            told.append((log(off), sum(at - t < 10.5 * DAY for t in past[-10:]) / 3, float(off < 1.5)))
            past.append(at)
        d, b, t = (x - y for x, y in zip(*told, strict=True))
        out.append(g._replace(contest=replace(g.contest, factors={"days": d, "busy": -b, "tired": -t})))
    return out


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s = fit(part[:size], home="cricket" not in sport).settings
    count = lambda rows, x: float(np.mean([surprise(g, f) for g, f in replay(rows, x)[0][size:]]))  # noqa: E731
    base, rows = count(part, s), dressed(part)
    return dict(sport=sport, size=size, base=base,
                **{w: count(rows, replace(s, factors=v)) - base for w, v in WAYS.items()})


BARS = (0.0, 1.0, 2.0, 4.0)


def gated(what):
    """Taken up only if the games learned from were told better by more than a bar, in all."""
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s, skip = fit(part[:size], home="cricket" not in sport).settings, int(0.2 * size)
    rows = dressed(part)
    x = replace(s, factors=WAYS["all .03"])
    was, new = (np.array([surprise(g, f) for g, f in replay(r, y)[0]]) for r, y in ((part, s), (rows, x)))
    gain, d = float((was - new)[skip:size].sum()), float((new - was)[size:].mean())
    return dict(sport=sport, size=size, base=float(was[size:].mean()), gain=gain, always=d,
                **{f"bar {b}": d if gain > b else 0.0 for b in BARS}, **{f"on {b}": float(gain > b) for b in BARS})


if __name__ == "__main__":
    todo = entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(gated if "gated" in sys.argv else job, sorted(todo, key=lambda j: -j[1])))
    if "gated" in sys.argv:
        WAYS = {k: None for k in ("always", *(f"bar {b}" for b in BARS), "on 2.0")}
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>10}" for w in WAYS))
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, w):10.1f}" for w in WAYS))
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, w) for k in names]):10.1f}" for w in WAYS))
    for z in level.SIZES:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, w, (z,)) for k in names]):10.1f}" for w in WAYS))
