"""W620: find a sport's place among the others, then let each number go by itself. The design."""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from math import log
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import begin, fit, replay, surprise

from . import kin, relations

KEPT = Path(".data/climb/release.json")
SIZES, MOST = (400, 1000, 2500, 6000), 2000
SPORTS = kin.KNOWN | {k: [k] for k in relations.SPORTS}
AWAY = kin.AWAY | {"one-day cricket", "women's cricket"}
WAYS = {f"then {g}": g for g in (0.06, 0.12, 0.25, 0.5)}


def games(league):
    return relations.games(league) if league in relations.SPORTS else kin.games(league)


def without(sport):
    """The four directions with one sport left out, the longest first."""
    _, cov = kin.kin(json.loads(kin.WIDE.read_text()), out=sport, centre=0.0)
    val, vec = np.linalg.eigh(cov)
    top = np.argsort(-val)[:4]
    return tuple(map(tuple, (vec[:, top] * np.sqrt(val[top])).T))


def trial(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    adapt.WAYS = without(sport)
    forget = 400 if sport == "tennis" else None
    part = games(league)[at:at + size + after]
    learn, home = part[:size], sport not in AWAY
    told = {"start": begin(learn, home=home)}
    placed = fit(learn, home=home, forget=forget).settings
    told["placed"] = placed
    told["free"] = fit(learn, told["start"], forget=forget).settings
    for name, give in WAYS.items():
        told[name] = fit(learn, placed, give=give, forget=forget).settings
    chances = {k: [f for _, f in replay(part, s, forget=forget)[0][size:]] for k, s in told.items()}
    late = part[size:]
    out = dict(sport=sport, league=league, size=size, at=at,
               **{k: float(np.mean([surprise(g, f) for g, f in zip(late, x, strict=True)]))
                  for k, x in chances.items()})
    for name, these in (("mean of placed, free", ("placed", "free")),
                        ("mean of placed, then .25", ("placed", "then 0.25")),
                        ("mean of three", ("placed", "free", "then 0.25"))):
        total = 0.0
        for i, g in enumerate(late):
            c = np.mean([chances[k][i].chances for k in these], axis=0)
            if len(c) == 2 and g.margin == 0:
                total -= (log(c[0]) + log(c[1])) / 2
            else:
                f = chances["placed"][i]
                total -= log(c[0 if g.margin < -f.level else -1 if g.margin > f.level else 1])
        out[name] = total / len(late)
    return out


def table(got, base="placed"):
    names = [k for k in got[0] if k not in ("sport", "league", "size", "at", base)]
    print(f"beside {base}, ten-thousandths, and the worst sport")
    for w in names:
        line = []
        for z in SIZES:
            by = {}
            for r in got:
                if r["size"] == z:
                    by.setdefault(r["sport"], []).append(r[w] - r[base])
            m = [np.mean(v) for v in by.values()]
            line.append(f"{1e4 * np.mean(m):+6.1f} ({1e4 * max(m):+5.0f}, {np.mean(np.array(m) < 0):.0%})")
        print(f"{w:26}", "  ".join(line))
    for w in names[1:]:
        print(w)
        for k in SPORTS:
            line = [[r[w] - r[base] for r in got if r["sport"] == k and r["size"] == z] for z in SIZES]
            print(f"  {k:28}", "  ".join(f"{1e4 * np.mean(x):+5.0f}" if x else "    ." for x in line))


if __name__ == "__main__":
    if sys.argv[1] == "design":
        jobs = []
        for sport, ks in SPORTS.items():
            for k in ks:
                n = len(games(k))
                for z in SIZES:
                    after = min(MOST, n - z)
                    if after < 400:
                        continue
                    m = min(4 if len(ks) == 1 else 2 if len(ks) == 2 else 1, max(1, n // (z + after)))
                    jobs += [(sport, k, z, int((n - z - after) * i / max(1, m - 1)), after) for i in range(m)]
        print(len(jobs), "windows", flush=True)
        with ProcessPoolExecutor(18) as pool:
            got = list(pool.map(trial, sorted(jobs, key=lambda j: -j[2])))
        KEPT.write_text(json.dumps(got))
        table(got)
