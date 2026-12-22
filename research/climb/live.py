"""W646: settings found again as results come.

    python -m research.climb.live counts
    python -m research.climb.live freeze
    python -m research.climb.live score     # once
    python -m research.climb.live verify

``statseye.adapt.fit`` finds the settings of a sport once. ``statseye.adapt.Live`` finds them again each
time a quarter more results are out. Both start from the same results, and both learn from every later one.
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from math import log
from pathlib import Path

import numpy as np

from statseye.adapt import GROW, Live, Played, fit, replay, surprise

from . import bolder, carries, strangers
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen44.json", HERE / "results49.json"
SIZES = (50, 200, 1000, 2500)
LEVEL = {"women's football, colleges": ("carries", "soccer-w"), "field hockey, colleges": ("carries", "field_hockey"),
         "ice hockey, colleges": ("carries", "hockey"), "rugby union, nations since 1950": ("carries", "mru"),
         "French, Dutch and Italian first divisions to 1992": ("strangers", "france", "holland", "italy"),
         "FA Cup, 1871 to 2012": ("strangers", "facup")}
GROUPS = {k: tuple(("bolder", x) for x in v) for k, v in bolder.NEW.items()} | {
    k: tuple((v[0], x) for x in v[1:]) for k, v in LEVEL.items()}


@lru_cache(4)
def games(which) -> list[Played]:
    source, k = which
    return [g._replace(measures=None) for g in {"bolder": bolder, "carries": carries, "strangers": strangers}[source].games(k)]


def jobs():
    out = []
    for name, some in GROUPS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = 1000 if n >= size + 1000 else 300
                room = n - size - after
                if room >= 0:
                    many = min(6 // len(some), 1 + room // after)
                    out += [(name, size, int(room * (i + 0.5) / many), after, k) for i in range(many)]
    return out


def lost(g: Played, one, two) -> tuple[float, float]:
    """The loss of both. Where only one of them knows that a game may end level, who won if somebody did."""
    if len(one.chances) == len(two.chances):
        return surprise(g, one), surprise(g, two)
    if g.margin == 0:
        return 0.0, 0.0
    x, y = (f.chances[-1 if g.margin > 0 else 0] / (f.chances[-1] + f.chances[0]) for f in (one, two))
    return -log(x), -log(y)


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    part = sorted(games(k)[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    done, asked = sorted(part, key=lambda g: (g.ready, g.contest.event)), part[size:]
    first = 0
    while first < len(done) and done[first].ready <= asked[0].contest.at:
        first += 1
    if first < 20:
        return None  # A day or a tournament with nearly nothing out before it.
    begun = time.process_time()
    settings = fit(done[:first]).settings
    once, live = time.process_time() - begun, Live(done[:first])
    still, looked, spent, told_ = {g.contest.event: f for g, f in replay(part, settings)[0]}, live.looked, 0.0, []
    for g in asked:
        while first < len(done) and done[first].ready <= g.contest.at:
            live.learn(done[first])
            first += 1
        begun = time.process_time()
        f = live.forecast(g.contest)
        if live.looked != looked:
            looked, spent = live.looked, spent + time.process_time() - begun
        told_.append(lost(g, still[g.contest.event], f))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in asked]
    return job, [np.array(x) for x in zip(*told_, strict=True)], week, once, spent


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = [r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r]
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=646) for k in GROUPS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1)] for k in GROUPS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in GROUPS}
    return body, {s: [float(np.mean([r[i] for r in got if r[0][1] == s])) for i in (3, 4)] for s in SIZES}


def settings():
    return dict(grow=GROW, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in GROUPS.items():
            for k in some:
                g, own = games(k), [j[1] for j in rows if j[4] == k]
                print(f"{name} | {k[1]} {len(g)} games, {g[0].contest.season} to {g[-1].contest.season},",
                      f"level {np.mean([x.margin == 0 for x in g]):.4f}", {s: own.count(s) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W646")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body | {"seconds": took}, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k, *(f"   {a} {b}" for a, b in v.items()), sep="\n")
        print("seconds to find the settings once, and to find them again later", took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        del kept["seconds"]
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W646 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W646 count is not reproduced")
