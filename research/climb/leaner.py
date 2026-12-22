"""W647: settings looked for from twenty games on, and with less looking.

    python -m research.climb.leaner counts
    python -m research.climb.leaner freeze
    python -m research.climb.leaner score     # once
    python -m research.climb.leaner verify

``short`` asks if a past of 20 to 90 games is enough to look for settings in. ``long`` asks if the
shorter searches cost anything from 100 games on, and ``counted`` the same where games carry other numbers.
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay

from . import fair, live, longer
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen45.json", HERE / "results50.json"
SHORT, LONG, AFTER = (20, 30, 45, 65, 90), (100, 200, 400, 1000, 2500), 300
COUNTED = {"men's college basketball": ("mbb",), "women's college basketball": ("wbb",), "NBA": ("nba",), "WNBA": ("wnba",), "NFL": ("nfl",),
           "college football": ("cfb",), "ice hockey, NHL": ("nhl",), "baseball, MLB": ("mlb",), "Australian football": ("afl",), "men's tennis": ("atp",),
           "women's tennis": ("wta",), "women's college volleyball": ("div1", "div2", "div3"), "men's college volleyball": ("mens-one", "mens-three"),
           "men's T20 between nations": ("cricket/t20s_male",)}


@lru_cache(4)
def games(part, k):
    return fair.games(k) if part == "counted" else live.games(k)


def jobs():
    out = []
    for part, groups, sizes, most in (("short", live.GROUPS, SHORT, 24), ("long", live.GROUPS, LONG, 8), ("counted", COUNTED, LONG, 8)):
        rng = np.random.default_rng(647)
        for name, some in groups.items():
            for k in some:
                n = len(games(part, k))
                for size in sizes:
                    after = AFTER if part == "short" else 1000
                    room = n - size - after
                    many = min(max(1, most // len(some)), 1 + max(0, room) // after)
                    if room >= 0:  # One in each equal stretch, wherever it falls.
                        out += [(name, size, int(room * (i + rng.random()) / many), after, k, part) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k, part = job
    some = sorted(games(part, k)[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    forecasts, took = [], []
    for old in (True, False):
        longer(old)
        begun = time.process_time()
        s = fit(some[:size]).settings
        took.append(time.process_time() - begun)
        forecasts.append(replay(some, s)[0][size:])
    lost = np.array([live.lost(g, a, b) for (g, a), (_, b) in zip(*forecasts, strict=True)]).T
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, [*lost], week, took


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][5], r[0][0], r[0][1], r[0][4], r[0][2]))
    body, seconds = {}, {}
    for part, groups, sizes in (("short", live.GROUPS, SHORT), ("long", live.GROUPS, LONG), ("counted", COUNTED, LONG)):
        mine = [r for r in got if r[0][5] == part]
        for name, some in (("all sizes", sizes), *((f"{s} games", (s,)) for s in sizes)):
            by = {k: resampled([(r[0][:5], r[1], r[2]) for r in mine if r[0][0] == k], 1, 0, some, seed=647) for k in groups
                  if any(r[0][0] == k and r[0][1] in some for r in mine)}
            body[f"{part}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
        seconds[part] = {s: [float(np.mean([r[3][w] for r in mine if r[0][1] == s])) for w in (0, 1)] for s in sizes}
        body[f"{part}, forecasts"] = sum(len(r[2]) for r in mine)
    return body, seconds


def settings():
    longer(False)
    return dict(ways=[list(w) for w in adapt.WAYS], least=adapt.LEAST, also=adapt.ALSO, step=adapt.STEP, enough=adapt.ENOUGH, seen=adapt.SEEN,
                windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for part, groups in (("short", live.GROUPS), ("long", live.GROUPS), ("counted", COUNTED)):
            for name, some in groups.items():
                own = [j[1] for j in rows if j[0] == name and j[5] == part]
                print(part, "|", name, [len(games(part, k)) for k in some], {s: own.count(s) for s in sorted({*own})},
                      f"with other numbers {np.mean([bool(g.measures) for k in some for g in games(part, k)]):.2f}")
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W647")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body | {"seconds": took}, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            if isinstance(v, int):
                print(k, v)
            else:
                print(k, *(f"   {a:52} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]" for a, b in v.items()
                           if "all sizes" in k or a == "mean"), sep="\n")
        print("seconds, before and after", took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        del kept["seconds"]
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W647 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W647 count is not reproduced")
