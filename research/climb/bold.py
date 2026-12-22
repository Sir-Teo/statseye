"""W627, design: the spread that tells who wins, learned as results come where nothing ends level."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adapt import replay, surprise

from . import level, lopsided, newcomers, relations, ties

KEPT = Path(".data/climb/bold.json")
WAYS = {f"{a} {b}": (a, b) for a in (0.05, 0.1, 0.2) for b in (0.0, 0.002, 0.004, 0.008, 0.016)}
SPORTS = [*lopsided.SHUT, "t20s", "ntb", "one-day cricket", "women's cricket"]


def games(k):
    return relations.games(k) if k in relations.SPORTS else newcomers.games(k) if k in ("t20s", "ntb") else level.games(k)


def tracked(told, s, sd, back):
    return lopsided.tracked(told, s, (0.0, sd, 0.0), (0.0, back, 0.0))


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after = what
    part = games(sport)[at:at + size + after]
    s = ties.plain(part[:size]) if "cricket" not in sport and sport not in ("t20s", "ntb") else (
        ties.adapt.fit(part[:size], home=False).settings)
    told = replay(part, s)[0]
    if s.band:
        return None
    count = lambda x: float(np.mean([surprise(g, f) for g, f in x[size:]]))  # noqa: E731
    now = count(told)
    return dict(sport=sport, size=size, at=at, base=now, **{w: count(tracked(told, s, *v)) - now for w, v in WAYS.items()})


def jobs():
    out = []
    for k in SPORTS:
        n = len(games(k))
        for size in level.SIZES:
            after = min(1500, max(400, size))
            if n >= size + after:
                many = min(6, 1 + (n - size - after) // after)
                out += [(k, size, int((n - size - after) * i / max(1, many - 1)), after) for i in range(many)]
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = [r for r in pool.map(job, sorted(jobs(), key=lambda j: -j[1])) if r]
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})
    print(f"{'':28}", *(f"{w:>9}" for w in WAYS))

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return 1e4 * np.mean(by) if by else np.nan

    for k in names:
        print(f"{k:28}", *(f"{cell(k, w):9.1f}" for w in WAYS))
    print(f"{'mean':28}", *(f"{np.mean([cell(k, w) for k in names]):9.1f}" for w in WAYS))
    for z in level.SIZES:
        print(f"{z:<28}", *(f"{np.nanmean([cell(k, w, (z,)) for k in names]):9.1f}" for w in WAYS))
