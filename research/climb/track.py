"""W625, design: the width of a draw and the spread that tells who wins, learned as results come.

Two numbers in logs, beside the settings, with a doubt of their own. Each result moves them as a
strength is moved, by what it says and by how unsure they are, and a little doubt comes back with
every game. The filter reads neither as it learns, so strengths stay as they were.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import exp, log
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import replay, surprise

from . import level, ties

KEPT = Path(".data/climb/track.json")
STEP = 1e-3


def moved(f, s, at):
    band, out = exp(at[0]), exp(at[1])
    doubt = f.doubt**2
    return replace(f, level=s.band * s.scale * band, close=((s.out * s.scale * out) ** 2 + doubt) ** 0.5,
                   spread=((s.stray * s.scale * out) ** 2 + doubt) ** 0.5)


def tracked(told, s, first=(0.1, 0.1), back=(0.0, 0.0), start=(0.0, 0.0)):
    """Each forecast read with what the results out before it have taught."""
    if not s.band:
        return told
    x, p = list(start), [[first[0] ** 2, 0.0], [0.0, first[1] ** 2]]
    done, k, out = sorted(told, key=lambda t: t[0].ready), 0, []
    for g, f in told:
        while k < len(done) and done[k][0].ready <= g.contest.at:
            was, f0 = done[k]
            k += 1
            c = moved(f0, s, x).chances
            up = [moved(f0, s, (x[0] + STEP, x[1])).chances, moved(f0, s, (x[0], x[1] + STEP)).chances]
            d = [[(log(a) - log(b)) / STEP for a, b in zip(u, c, strict=True)] for u in up]
            i = 1 + (was.margin > 0) - (was.margin < 0)
            info = [[sum(q * v * w for q, v, w in zip(c, d[a], d[b], strict=True)) for b in (0, 1)] for a in (0, 1)]
            det = p[0][0] * p[1][1] - p[0][1] ** 2
            a = p[1][1] / det + info[0][0]
            b = -p[0][1] / det + info[0][1]
            e = p[0][0] / det + info[1][1]
            det = a * e - b * b
            p = [[e / det, -b / det], [-b / det, a / det]]
            x = [min(1.0, max(-1.0, x[j] + p[j][0] * d[0][i] + p[j][1] * d[1][i])) for j in (0, 1)]
            p[0][0] += back[0] ** 2
            p[1][1] += back[1] ** 2
        out.append((g, moved(f, s, x)))
    return out


WAYS = {
    "still": dict(),
    "slow": dict(back=(0.002, 0.001)),
    "slow, wide": dict(first=(0.2, 0.1), back=(0.002, 0.001)),
    "mid": dict(back=(0.004, 0.002)),
    "mid, wide": dict(first=(0.2, 0.1), back=(0.004, 0.002)),
    "quick": dict(back=(0.008, 0.004)),
    "band only": dict(first=(0.15, 1e-6), back=(0.004, 0)),
    "mid, placed": dict(back=(0.004, 0.002), start=(0.08, -0.04)),
    "quick, placed": dict(back=(0.008, 0.004), start=(0.08, -0.04)),
}
OPEN = [*level.OPEN, "australian football", "nfl"]


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, which = what
    part = (ties.games if which else level.games)(which or sport)[at:at + size + after]
    s = ties.plain(part[:size]).settings
    told = replay(part, s)[0]
    count = lambda x: float(np.mean([surprise(g, f) for g, f in x[size:]]))  # noqa: E731
    base = count(told)
    return dict(sport=sport, size=size, at=at, which=which, base=base,
                once=count(replay(part, ties.ends(part[:size], s))[0]) - base,
                **{k: count(tracked(told, s, **v)) - base for k, v in WAYS.items()})


def jobs():
    out = [(*j[:4], j[4]) for j in ties.jobs()]
    for k in OPEN:
        n = len(level.games(k))
        for size in level.SIZES:
            after = min(1500, max(400, size))
            if n >= size + after:
                many = min(4, 1 + (n - size - after) // after)
                out += [(k, size, int((n - size - after) * i / max(1, many - 1)), after, None) for i in range(many)]
    return out


def group(k):
    return "soccer leagues" if k.startswith("soccer") else k


ENDS = {"after": (0.2, 0.1, 0.004, 0.002)}


def inside(games, ends):
    """The same search, with the ends learned as it looks."""
    kept = adapt.begin
    adapt.begin = lambda *a, **k: replace(kept(*a, **k), ends=ends)
    try:
        return ties.plain(games).settings
    finally:
        adapt.begin = kept


def built(what):
    """As built into the filter: put on after the search, or there while it looks."""
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, which = what
    part = (ties.games if which else level.games)(which or sport)[at:at + size + after]
    s = ties.plain(part[:size]).settings
    count = lambda x: float(np.mean([surprise(g, f) for g, f in replay(part, x)[0][size:]]))  # noqa: E731
    base, on = count(s), ENDS["after"]
    if not s.band:
        return None
    return dict(sport=sport, size=size, base=base, after=count(replace(s, ends=on)) - base,
                inside=count(inside(part[:size], on)) - base,
                wider=count(inside(part[:size], (0.3, 0.15, 0.004, 0.002))) - base)


if __name__ == "__main__" and sys.argv[1:] == ["built"]:
    with ProcessPoolExecutor(18) as pool:
        got = [r for r in pool.map(built, sorted(jobs(), key=lambda j: -j[1])) if r]
    names = sorted({group(r["sport"]) for r in got})
    for w in ("after", "inside", "wider"):
        by = {k: {z: 1e4 * np.mean(v) for z in level.SIZES if (v := [
            r[w] for r in got if group(r["sport"]) == k and r["size"] == z])} for k in names}
        print(w, {k: round(np.mean(list(v.values())), 1) for k, v in by.items()}, "mean",
              round(np.mean([np.mean(list(v.values())) for v in by.values()]), 1), "by size",
              {z: round(np.mean([v[z] for v in by.values() if z in v]), 1) for z in level.SIZES})
elif __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(jobs(), key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = list(dict.fromkeys(group(r["sport"]) for r in sorted(got, key=lambda r: r["sport"])))
    print(f"{'':14}", *(f"{k[:11]:>12}" for k in names), "        mean  under 1000   1000 up")
    for w in ("once", *WAYS):
        def cell(k, sizes=level.SIZES, w=w):
            v = [np.mean([r[w] for r in got if group(r["sport"]) == k and r["size"] == z]) for z in sizes
                 if any(group(r["sport"]) == k and r["size"] == z for r in got)]
            return 1e4 * np.mean(v)
        print(f"{w:14}", *(f"{cell(k):12.1f}" for k in names), f"{np.mean([cell(k) for k in names]):12.1f}",
              f"{np.mean([cell(k, level.SIZES[:3]) for k in names]):11.1f}",
              f"{np.mean([cell(k, level.SIZES[3:]) for k in names]):9.1f}")
