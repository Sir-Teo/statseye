"""W634, design: what a win says beyond its margin, and what a shock does to what was known.

``win``: so much is added to a bent margin for having won, and taken off for having lost.
``shock``: after a result further from what was expected than luck and doubt allow, the doubt about
both sides grows, by this share of how far sides are apart for each unit beyond.
Each is one number, nought for the filter as it is, looked for after ``fit`` with the noise beside it.
``same`` looks for the noise alone, so that a further search is not credited.
"""

import inspect
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import exp
from pathlib import Path

import numpy as np

from statseye import _rerun
from statseye.adapt import _search, fit

from . import arrivals, entrants, level, strangers

KEPT = Path(".data/climb/shock.json")


def _changed():
    """The quick replay with the two put in, from its own source, so that all else stays alike."""
    text = inspect.getsource(_rerun).replace("from .skill", "from statseye.skill")
    for old, new in (
        ("def loss(self, s: Settings, skip: int = 0) -> float:", "def loss(self, s, skip=0, win=0.0, shock=0.0):"),
        ("            seen = var + noise\n", "            seen = var + noise\n            off = s.cap * tanh(margin / s.scale / s.cap)"
         " + win * ((margin > 0) - (margin < 0)) - gap\n"),
        ("mean[:n] += col * ((s.cap * tanh(margin / s.scale / s.cap) - gap) / seen)", "mean[:n] += col * (off / seen)"),
        ("            m += 1\n", "            m += 1\n            if shock and (far := off * off / seen - 1) > 0:\n"
         "                cov[i, i] += shock * wide * min(far, 8)\n                cov[j, j] += shock * wide * min(far, 8)\n"),
    ):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    space = {"__name__": "changed"}
    exec(compile(text, "changed", "exec"), space)  # noqa: S102
    return space["plan"]


plan = _changed()
WAYS = {"same": (0, 0), "win": (1, 0), "shock": (0, 1)}
UNIT = dict(win=0.2, shock=0.03)


def placed(games, s, way, warm=0.2):
    skip, quick = int(warm * len(games)), plan(games)

    def count(at):
        x = replace(s, noise=s.noise * exp(0.25 * at[0]))
        more = dict(win=UNIT["win"] * at[1] if way[0] else 0.0, shock=UNIT["shock"] * at[1] if way[1] else 0.0)
        if more["shock"] < 0:
            raise ValueError
        return quick.loss(x, skip, **more) + sum(v * v for v in at) / 2, (x, more)

    return _search(count, [0.5, 0.5] if any(way) else [0.5], 0.1, 12)[1][1]


def rows(where):
    kind, k = where
    return arrivals.games(k) if kind == "arrivals" else strangers.games(k) if kind == "strangers" else entrants.rows(where)


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = rows(where)[at:at + size + after]
    s, whole = fit(part[:size], home="cricket" not in sport).settings, plan(part)
    base, out = whole.loss(s, size) / (len(part) - size), {}
    for w, way in WAYS.items():
        x, more = placed(part[:size], s, way)
        out[w] = whole.loss(x, size, **more) / (len(part) - size) - base
        out["at " + w] = more.get(w, x.noise / s.noise)
    return dict(sport=sport, size=size, base=base, **out)


def jobs():
    return (entrants.jobs() + [(j[0], *j[1:4], ("arrivals", j[4])) for j in arrivals.jobs()]
            + [(j[0], *j[1:4], ("strangers", j[4])) for j in strangers.jobs()])


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(jobs(), key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':46}", *(f"{w:>8}" for w in WAYS), "  at win  at shock")
    for k in names:
        print(f"{k:46}", *(f"{1e4 * cell(k, w):8.1f}" for w in WAYS), f"{cell(k, 'at win'):8.3f} {cell(k, 'at shock'):8.3f}")
    print(f"{'mean':46}", *(f"{1e4 * np.mean([cell(k, w) for k in names]):8.1f}" for w in WAYS))
    print(f"{'median':46}", *(f"{1e4 * np.median([cell(k, w) for k in names]):8.1f}" for w in WAYS))
    for z in level.SIZES:
        print(f"{z:<46}", *(f"{1e4 * np.nanmean([cell(k, w, (z,)) for k in names]):8.1f}" for w in WAYS))
