"""W648: half the looking beside a game's other numbers.

    python -m research.climb.beside freeze
    python -m research.climb.beside score     # once
    python -m research.climb.beside verify

One of the three shorter searches of W647 by itself: the one that only games with other numbers meet.
"""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay

from . import fair, live, whole_box
from .leaner import COUNTED
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen46.json", HERE / "results51.json"
SIZES, AFTER = (100, 200, 400, 1000, 2500), 1000


def jobs():
    out, rng = [], np.random.default_rng(648)
    for name, some in COUNTED.items():
        for k in some:
            n = len(fair.games(k))
            for size in SIZES:
                room = n - size - AFTER
                many = min(max(1, 16 // len(some)), 1 + max(0, room) // AFTER)
                if room >= 0:
                    out += [(name, size, int(room * (i + rng.random()) / many), AFTER, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    some = sorted(fair.games(k)[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    forecasts, took = [], []
    for games, old in ((some, True), (some, False), ([g._replace(measures=None) for g in some], False)):
        whole_box(old)
        begun = time.process_time()
        s = fit(games[:size]).settings
        took.append(time.process_time() - begun)
        forecasts.append(replay(games, s)[0][size:])
    lost = np.array([live.lost(g, a, b) for (g, a), (_, b) in zip(*forecasts[:2], strict=True)]).T
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, [*lost], week, took


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, some in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, some, seed=648) for k in COUNTED
              if any(r[0][0] == k and r[0][1] in some for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["forecasts"] = sum(len(r[2]) for r in got)
    return body, {s: [float(np.mean([r[3][w] for r in got if r[0][1] == s])) for w in (0, 1, 2)] for s in SIZES}


def settings():
    whole_box(False)
    return dict(least=adapt.LEAST, also=adapt.ALSO, step=adapt.STEP, enough=adapt.ENOUGH, seen=adapt.SEEN, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W648")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body | {"seconds": took}, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k, v if isinstance(v, int) else "", *(() if isinstance(v, int) else (
                f"   {a:40} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]" for a, b in v.items() if k == "all sizes" or a == "mean")), sep="\n")
        print("seconds before, after, and with scores alone", took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        del kept["seconds"]
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W648 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W648 count is not reproduced")
