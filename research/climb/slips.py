"""W638: one score typed wrong should not spoil a sport.

    python -m research.climb.slips freeze
    python -m research.climb.slips score     # once
    python -m research.climb.slips verify

The windows are those of W637 with no slip of their own in what is learned from. One of the games
learned from is then given a margin 30 to 10,000 times the middle one, and what shipped before is
put beside what ships.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from math import sqrt
from pathlib import Path
from statistics import median

import numpy as np

from statseye import adapt
from statseye.presets import untuned

from .carries import SPORTS, games, jobs
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen36.json", HERE / "results40.json"
ONLY = [k for k in SPORTS if "with the league" not in k]
SIZES = (100, 200, 400, 1000, 2500)


def before(games, *, home=True):
    """As ``statseye.adapt.begin`` was until W638."""
    wide = sqrt(sum(g.margin**2 for g in games) / len(games))
    return untuned(wide, draws=sum(g.margin == 0 for g in games) / len(games), home=home, odds=False)


def middle(part):
    return median(abs(g.margin) for g in part if g.margin)


def windows():
    """Each with the game that will be typed wrong, and by how much."""
    out, rng = [], np.random.default_rng(638)
    for sport, size, at, after, k in jobs():
        if sport in ONLY and size in SIZES:
            slip, times = int(rng.integers(size)), float(np.round(30 * (10000 / 30) ** rng.random()))
            learn = games(k)[at:at + size]
            if max(abs(g.margin) for g in learn) <= adapt.FREAK * middle(learn):
                out.append((sport, size, at, after, k, slip, times))
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k, slip, times = job
    part, ships = games(k)[at:at + size + after], adapt.begin
    typed = list(part)
    typed[slip] = part[slip]._replace(margin=(1 if part[slip].margin >= 0 else -1) * times * middle(part[:size]))
    lost, found = [], []
    for some, start in ((part, before), (part, ships), (typed, before), (typed, ships)):
        adapt.begin = start
        try:
            s = adapt.fit(some[:size]).settings
        finally:
            adapt.begin = ships
        found.append(s)
        lost.append(np.array([adapt.surprise(g, f) for g, f in adapt.replay(some, s)[0][size:]]))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, found[0] == found[1]


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(windows(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (ONLY.index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {"clean windows": len(got), "clean windows unchanged": sum(r[3] for r in got)}
    for name, new, old in (("a slip, now beside before", 3, 2), ("a slip beside none, before", 2, 0), ("a slip beside none, now", 3, 1)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, old, SIZES, seed=638) for k in ONLY}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["counted"] = sum(len(r[2]) for r in got)
    return body


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(freak=adapt.FREAK, windows=windows())) + "\n")
        print(len(windows()), "windows")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W638")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(dict(freak=adapt.FREAK, windows=windows())))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name, "" if isinstance(r, dict) else r)
            for k, v in r.items() if isinstance(r, dict) else ():
                print("  ", k, round(v["delta"], 5), [round(x, 5) for x in v["interval"]])
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W638 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W638 count is not reproduced")
