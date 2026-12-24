"""W673: settings of races looked for on the last races first. See plan70.md.

    python -m research.climb.rough freeze
    python -m research.climb.rough score     # once
    python -m research.climb.rough verify
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import cache, partial
from pathlib import Path
from time import perf_counter

import numpy as np

from statseye import race

from .races import AFTER, DAY, KINDS, _horses, misses, whole
from .relations import resampled, told
from .stepwise import least

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen70.json", HERE / "results78.json"
TRACKS = ("30", "35", "36", "42", "43", "45", "46", "47", "48", "50", "51", "55")
"""The Japanese tracks of which nothing was forecast before. Ohi, Kochi and the national ones were used in W672."""
PAST, WINDOWS = 1000, 10


@cache
def races(track):
    return sorted((r for r in _horses((track,)) if r), key=lambda r: (r.race.at, r.race.event))


def jobs():
    out, rng = [], np.random.default_rng(673)
    for track in TRACKS:
        room = len(races(track)) - PAST - AFTER
        out += [(track, int(room * (i + rng.random()) / WINDOWS)) for i in range(WINDOWS)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    track, at = job
    some = [whole(r) for r in races(track)[at:at + PAST + AFTER]]
    rest, begun = some[PAST:], some[PAST].race.at
    past = [r for r in some[:PAST] if r.ready <= begun]
    late = sorted((r for r in some if r.ready > begun), key=lambda r: (r.ready, r.race.event))
    out, took = [], []
    for rough in (PAST, 300):
        race._least = partial(least, beginning=max(0, len(past) - rough))
        start = perf_counter()
        found = race.fit(past)
        took.append(perf_counter() - start)
        model, first, rows = found.model(), 0, []
        for r in rest:
            while first < len(late) and late[first].ready <= r.race.at:
                model.learn(late[first])
                first += 1
            rows.append(misses(model.forecast(r.race), r))
        out.append(np.array(rows))
    return job, out, [(int(r.race.at / DAY / 365.25), int((r.race.at / DAY + 3) // 7)) for r in rest], took


def measure():
    with ProcessPoolExecutor(14) as ran:
        got = list(ran.map(one, jobs()))
    print("seconds to fit, all races and rough first:", np.mean([g[3] for g in got], 0).round(2))
    body = {}
    for k, kind in enumerate(KINDS):
        by = {t: resampled([((t, PAST, job[1]), [x[0][:, k], x[1][:, k]], week) for job, x, week, _ in got if job[0] == t], 1, 0, (PAST,), seed=673) for t in TRACKS}
        body[kind] = {t: told(*v) for t, v in by.items()} | {"mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(jobs()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W673")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(jobs()))
        RESULT.write_text(json.dumps(measure(), indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W673 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W673 count is not reproduced")
