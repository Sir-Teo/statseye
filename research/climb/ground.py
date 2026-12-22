"""W620: a side's own home edge, added to settings already found. The design."""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise
from statseye.skill import Kind

from .release import AWAY, SPORTS, games, without
from .shape import dressed

KEPT = Path(".data/climb/ground.json")
SIZES, MOST = (400, 1000, 2500, 6000, 15000), 3000
WAYS = {f"{sd} {carry}": Kind(sd, 0.0, carry) for sd in (0.03, 0.05, 0.08, 0.12) for carry in (0.9, 1.0)}


def trial(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    adapt.WAYS = without(sport)
    part = games(league)[at:at + size + after]
    s = fit(part[:size]).settings
    rows = dressed(part, True, False)
    count = lambda x, rows=rows: float(np.mean([surprise(g, f) for g, f in replay(rows, x)[0][size:]]))  # noqa: E731
    base = count(s, part)
    return dict(sport=sport, size=size, at=at, base=base) | {
        w: count(replace(s, kinds={**s.kinds, "ground": k})) - base for w, k in WAYS.items()}


if __name__ == "__main__":
    jobs = []
    for sport, ks in SPORTS.items():
        for k in ks if sport not in AWAY else ():
            n = len(games(k))
            for z in SIZES:
                after = min(MOST, n - z)
                if after < 400:
                    continue
                m = min(6 if len(ks) == 1 else 1, max(1, n // (z + after)))
                jobs += [(sport, k, z, int((n - z - after) * i / max(1, m - 1)), after) for i in range(m)]
    print(len(jobs), "windows", flush=True)
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(trial, sorted(jobs, key=lambda j: -j[2])))
    KEPT.write_text(json.dumps(got))
    for w in WAYS:
        line = []
        for z in SIZES:
            m = [np.mean([r[w] for r in got if r["sport"] == k and r["size"] == z]) for k in SPORTS
                 if any(r["sport"] == k and r["size"] == z for r in got)]
            line.append(f"{1e4 * np.mean(m):+5.1f} (worst {1e4 * max(m):+4.0f}, better {np.mean(np.array(m) < 0):.0%})")
        print(f"{w:10}", "  ".join(line))
    for w in ("0.05 1.0", "0.08 1.0"):
        print(w)
        for k in SPORTS:
            line = [[r[w] for r in got if r["sport"] == k and r["size"] == z] for z in SIZES]
            print(f"  {k:28}", "  ".join(f"{1e4 * np.mean(x):+6.1f}" if x else "     ." for x in line))
