"""W627, design: does the spread that tells who wins grow with the gap, learned as results come?

A third number beside the two of W625: the spread is multiplied by exp(k * gap / spread). It is
looked at in sports that never end level too, where W625 does nothing.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adapt import ENDS, replay, surprise

from . import follow, level, ties, track

KEPT = Path(".data/climb/lopsided.json")
STEP = 1e-3
SHUT = [k for k in level.SHUT if k not in ("nfl", "australian football")]
WAYS = {"k .05": (0.05, 0.001), "k .1": (0.1, 0.001), "k .2": (0.2, 0.002), "k .1 still": (0.1, 0.0),
        "k .05, spread too": (0.05, 0.001)}


def moved(f, s, x):
    more = exp(x[1] + x[2] * min(3.0, abs(f.mean) / f.close))
    doubt = f.doubt**2
    return replace(f, level=s.band * s.scale * exp(x[0]), close=((s.out * s.scale * more) ** 2 + doubt) ** 0.5,
                   spread=((s.stray * s.scale * more) ** 2 + doubt) ** 0.5)


def tracked(told, s, first, back):
    live = [i for i in range(3) if first[i]]
    x, p, q = np.zeros(3), np.diag([first[i] ** 2 for i in live]), np.diag([back[i] ** 2 for i in live])
    done, k, out = sorted(told, key=lambda t: t[0].ready), 0, []
    for g, f in told:
        while k < len(done) and done[k][0].ready <= g.contest.at:
            was, f0 = done[k]
            k += 1
            c = np.array(moved(f0, s, x).chances)
            d = []
            for i in live:
                y = x.copy()
                y[i] += STEP
                d.append([(log(a) - log(b)) / STEP for a, b in zip(moved(f0, s, y).chances, c, strict=True)])
            d = np.array(d)
            if len(c) == 2 and not was.margin:
                continue
            i = (1 + (was.margin > 0) - (was.margin < 0)) if len(c) == 3 else int(was.margin > 0)
            p = np.linalg.inv(np.linalg.inv(p) + (d * c) @ d.T)
            x[live] = np.clip(x[live] + p @ d[:, i], -1, 1)
            p = p + q
        out.append((g, moved(f, s, x)))
    return out


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    which = {"ties": ties.games, "follow": follow.games, "level": level.games}[where[0]]
    part = which(where[1])[at:at + size + after]
    s = ties.plain(part[:size])
    told = replay(part, s)[0]
    count = lambda x: float(np.mean([surprise(g, f) for g, f in x[size:]]))  # noqa: E731
    now = count(replay(part, replace(s, ends=ENDS))[0]) if s.band else count(told)
    out = dict(sport=sport, size=size, base=now)
    for w, (sd, back) in WAYS.items():
        two = (0.2, 0.1) if s.band else (0.0, 0.1 if "too" in w else 0.0)
        again = (0.004, 0.002) if s.band else (0.0, 0.002 if "too" in w else 0.0)
        out[w] = count(tracked(told, s, (*two, sd), (*again, back))) - now
    return out


def jobs():
    out = [(j[0], *j[1:4], ("ties", j[4])) for j in ties.jobs()]
    out += [(j[0], *j[1:4], ("follow", j[4])) for j in follow.jobs()]
    for k in track.OPEN + SHUT:
        n = len(level.games(k))
        for size in level.SIZES:
            after = min(1500, max(400, size))
            if n >= size + after:
                many = min(4, 1 + (n - size - after) // after)
                out += [(track.group(k), size, int((n - size - after) * i / max(1, many - 1)), after, ("level", k))
                        for i in range(many)]
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(jobs(), key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})
    print(f"{'':42}", *(f"{w:>18}" for w in WAYS))
    every = {w: [] for w in WAYS}
    for k in names:
        row = []
        for w in WAYS:
            by = [np.mean(v) for z in level.SIZES if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
            row.append(1e4 * np.mean(by))
            every[w].append(row[-1])
        print(f"{k:42}", *(f"{x:18.1f}" for x in row))
    print(f"{'mean':42}", *(f"{np.mean(every[w]):18.1f}" for w in WAYS))
    for z in level.SIZES:
        print(f"{z:42}", *(f"{1e4 * np.mean([np.mean([r[w] for r in got if (r['sport'], r['size']) == (k, z)]) for k in names if any((r['sport'], r['size']) == (k, z) for r in got)]):18.1f}" for w in WAYS))
