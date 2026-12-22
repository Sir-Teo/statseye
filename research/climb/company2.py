"""W633, design: how freely ``Kind.meet`` may be looked for. At most 1, and dearer or not."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye._rerun import plan
from statseye.adapt import NEWCOMER, _search, fit

from . import arrivals, entrants, level

KEPT = Path(".data/climb/company2.json")
UNITS = {"1": 1.0, ".5": 0.5, ".25": 0.25}


def placed(games, s, unit, warm=0.2):
    """``unit`` is the share that costs what one usual step does."""
    skip, k, quick = int(warm * len(games)), s.kinds["team"], plan(games)

    def count(at):
        x = replace(s, kinds={"team": replace(k, new=k.sd * NEWCOMER * at[0], meet=unit * at[1])})
        return quick.loss(x, skip) + sum(v * v for v in at) / 2, x

    return _search(count, [1.0, 0.5], 0.1, 12)[1][1]


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = (arrivals.games(where[1]) if where[0] == "arrivals" else entrants.rows(where))[at:at + size + after]
    s, whole = fit(part[:size], home="cricket" not in sport).settings, plan(part)
    base = whole.loss(s, size) / (len(part) - size)
    bare, out = replace(s, kinds={"team": replace(s.kinds["team"], new=0.0)}), {}
    for w, unit in UNITS.items():
        x = placed(part[:size], bare, unit)
        out[w] = whole.loss(x, size) / (len(part) - size) - base
        out["at " + w] = x.kinds["team"].meet
    k = s.kinds["team"]
    for v in (0.25, 0.5):
        out[f"set {v}"] = whole.loss(replace(s, kinds={"team": replace(k, meet=v)}), size) / (len(part) - size) - base
    return dict(sport=sport, size=size, base=base, **out)


if __name__ == "__main__":
    todo = entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(todo, key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names, ways = sorted({r["sport"] for r in got}), [*UNITS, "set 0.25", "set 0.5"]

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>9}" for w in ways), "  at .5")
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, w):9.1f}" for w in ways), f"{cell(k, 'at .5'):7.2f}")
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, w) for k in names]):9.1f}" for w in ways))
    for z in level.SIZES:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, w, (z,)) for k in names]):9.1f}" for w in ways))
