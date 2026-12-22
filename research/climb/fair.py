"""W644: whether a game's numbers help is judged on games that did not set their weights.

    python -m research.climb.fair counts
    python -m research.climb.fair freeze
    python -m research.climb.fair score     # once
    python -m research.climb.fair verify
    python -m research.climb.fair shipped   # the way of W641 on the ten new histories of W643 and W644

As W643, which missed: its weights were judged by the very games that had set them, and so they were
used where they did not help. Now each tenth of the past is judged by weights from the other nine.
This missed too, by a little, and ``fit`` is as it was.
"""

import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
from pathlib import Path
from time import process_time

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import behind, lent, shown
from .behind import CLEAR, HOLD, SIZES, both, summed
from .newcomers import _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT, PARTS = HERE / "frozen42.json", HERE / "results46.json", 10
OWN = {"mens-one": lambda: shown.volleyball("div1", "mensvolleyball/men"), "mens-three": lambda: shown.volleyball("div3", "mensvolleyball/men"),
       "womens-2025": lambda: shown.volleyball("div1", "mensvolleyball/women"),
       "mlb-older": lambda: shown.major("1920", "1959"), "atp-early": lambda: shown.tennis("atp", ("earlytennis",))}
NEW = {"men's college volleyball": ("mens-one", "mens-three"), "college volleyball, 2025": ("womens-2025",),
       "MLB, 1920 to 1959": ("mlb-older",), "men's tennis, 1991 to 2006": ("atp-early",),
       "smaller cricket cups": ("newercricket/odms_female", "newercricket/it20s_male", "newercricket/hnd_male")}
KNOWN = {k: (k,) for k in (*behind.KNOWN, "mlb-old", "afl-old", "challengers", "qualifying")}
"""Leagues used to find this, on games that were never forecast in a count before."""


@lru_cache(8)
def games(k):
    if k not in OWN:
        return behind.games(k)
    out = OWN[k]()
    held = {g.contest.event: g.measures for g in out}
    return [g._replace(measures=held[g.contest.event]) for g in _tidy(out)]


def scored():
    """Which games of each league were forecast in W640 to W643."""
    out = defaultdict(list)
    for _, size, at, after, k, *_ in [*shown.jobs({**shown.DESIGN, **shown.SPORTS, **shown.AGAIN}), *lent.jobs(), *behind.jobs()]:
        out[k].append((at + size, at + size + after))
    return out


def jobs():
    out = [(name, size, at, after, k) for name, some in NEW.items() for k in some for size in SIZES
           for at, after in lent.spread(len(games(k)), size)]
    seen = scored()
    for k in KNOWN:
        taken, n = list(seen[k]), len(games(k))
        for size in SIZES[2:]:
            after = min(1000, max(300, size))
            free = [a for a in range(0, n - size - after + 1, 100) if all(a + size + after <= x or a + size >= y for x, y in taken)]
            for x in (0.8, 0.5, 0.2):
                if free:
                    at = free[int(x * (len(free) - 1))]
                    out.append((k, size, at, after, k))
                    taken.append((at + size, at + size + after))
                    free = [a for a in free if abs(a - at) >= after]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    part, now = games(k)[at:at + size + after], adapt._boxed
    past, took, some = part[:size], [], []
    for way in (None, now, partial(both, parts=PARTS)):
        adapt._boxed = way or now
        began = process_time()
        some.append(fit(past if way else [g._replace(measures=None) for g in past]).settings)
        took.append(process_time() - began)
    adapt._boxed = now
    lost = [np.array([surprise(g, f) for g, f in replay(part, s)[0][size:]]) for s in some]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, [bool(s.box) for s in some[1:]], took


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for groups, name, sizes in ((NEW, "new", SIZES), (KNOWN, "known", SIZES[2:])):
        for old, what in enumerate(("none", "the way of W641")):
            body[f"{name}, beside {what}"] = summed(got, groups, sizes, old)
            for s in sizes:
                body[f"{name}, beside {what}, {s} games"] = summed(got, groups, (s,), old)
    body["switched on before, now, windows"] = {k: [*(sum(r[3][i] for r in got if r[0][0] == k) for i in (0, 1)),
                                                    sum(r[0][0] == k for r in got)] for k in (*NEW, *KNOWN)}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in (*NEW, *KNOWN)}
    return body, {s: [round(float(np.mean([r[4][w] for r in got if r[0][1] == s])), 3) for w in range(3)] for s in SIZES}


def held():
    """What ships beside no other numbers, on histories that had no part in finding it. Asked after the counts."""
    some = {}
    with ProcessPoolExecutor(17) as ran:
        for m in (behind, sys.modules[__name__]):
            got = sorted(ran.map(m.one, [j for j in m.jobs() if j[0] in m.NEW]), key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
            some |= {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, SIZES, seed=644) for k in m.NEW}
    return {k: told(*v) for k, v in some.items()} | {"mean": told(
        np.mean([v[0] for v in some.values()]), np.mean([v[1] for v in some.values()], axis=0))}


def settings():
    return dict(hold=HOLD, clear=CLEAR, parts=PARTS, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, k in dict.fromkeys((j[0], j[4]) for j in rows):
            g, own = games(k), [j[1] for j in rows if j[4] == k]
            print(name, "|", k, len(g), "games", g[0].contest.season, "to", g[-1].contest.season, {s: own.count(s) for s in SIZES},
                  f"{np.mean([bool(x.measures) for x in g]):.2f}", *(next(x.measures for x in g if x.measures) if name in NEW else ()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W644")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        shown.show(body, took)
    elif sys.argv[1] == "shipped":
        body = held()
        (HERE / "results47.json").write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        shown.show({"what ships, beside no other numbers": body}, {})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W644 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W644 count is not reproduced")
