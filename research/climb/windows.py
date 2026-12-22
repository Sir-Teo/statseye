"""W617: finding settings from short histories. The design, on windows of sports already used."""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import adapt, blind
from .selftune import fit, replay, surprise

SIZES = (150, 400, 1000, 2500, 6000)
MOST = 3000
"""Games counted after each window."""
USED = {**{k: (s, False) for k, s in adapt.DEVELOP.items()},
        **{k: (s, True) for s, ks in adapt.TESTED.items() for k in ks}}
KEPT = Path(".data/climb/windows.json")
WAYS = {f"{how} {give}": dict(how=how, give=give)
        for how in ("win", "margins", "both") for give in (0.12, 0.25, 0.5, 1.0)}


@lru_cache(2)
def games(name):
    league, old = name
    sport = USED[league][0]
    if old:
        rows, s = adapt.past(sport, league)
    else:
        rows = adapt.history(blind.known(sport, league))
        s = adapt.start(sport, json.loads(adapt.FROZEN.read_text())[sport])
    return sorted(rows, key=lambda g: (g.contest.at, g.contest.event)), s


def windows(n, size):
    """Up to four windows of one size, spread over a history, with games after each to count."""
    after = min(MOST, max(500, size))
    room = n - size - after
    if room < 0:
        return []
    many = min(4, 1 + room // (size + after))
    return [(int(room * i / max(1, many - 1)), after) for i in range(many)]


def varied(rows):
    """Whether margins say more than who won."""
    return len({abs(g.margin) for g in rows}) > 2


def find(rows, s, how, give, forget=None):
    if how == "win" or not varied(rows):
        return fit(rows, s, give=give, steps=(), forget=forget).settings
    half = s.scale / 2
    return fit(rows, s, give=give, steps=(-half, half) if how == "margins" else (-half, -half / 2, half / 2, half),
               forget=forget).settings


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = what
    rows, s = games(name)
    sport = USED[name[0]][0]
    forget = 400 if sport == "tennis" else None
    part = rows[at:at + size + after]
    count = lambda x: float(np.mean([surprise(g, f) for g, f in replay(part, x, forget=forget)[0][size:]]))  # noqa: E731
    base = count(s)
    return dict(sport=sport, league=name[0], size=size, at=at, after=after, base=base,
                seasons=len({g.contest.season for g in part[:size]}),
                **{w: count(find(part[:size], s, **v, forget=forget)) - base for w, v in WAYS.items()})


def table(got):
    sports = sorted({r["sport"] for r in got})
    for w in WAYS:
        line = []
        for size in SIZES:
            by = [np.mean([r[w] for r in got if r["size"] == size and r["sport"] == s]) for s in sports
                  if any(r["size"] == size and r["sport"] == s for r in got)]
            some = [r[w] for r in got if r["size"] == size]
            line.append(f"{np.mean(by) * 1e4:+6.1f} worst {max(by) * 1e4:+5.0f} up {np.mean(np.array(some) > 0):.2f}")
        print(f"{w:13}", " | ".join(line))


if __name__ == "__main__":
    if sys.argv[1] == "design":
        jobs = []
        for k, (_, old) in USED.items():
            n = len(games((k, old))[0])
            jobs += [((k, old), size, at, after) for size in SIZES for at, after in windows(n, size)]
        print(len(jobs), "windows", flush=True)
        with ProcessPoolExecutor(18) as pool:
            got = list(pool.map(job, jobs))
        KEPT.write_text(json.dumps(got))
        table(got)
