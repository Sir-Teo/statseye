"""W666: how far a total may stray goes with how uneven the sides are, where a sport's past games say so. See plan63.md.

It did not hold and was taken out again, so this runs only with the code of commit 3076a62:

    git worktree add ../spread 3076a62   # and there, with the data beside it
    python -m research.climb.spread verify
"""

import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import scores
from statseye.scores import Scored

from . import echo, enough
from .counted import _ahead
from .newcomers import _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen63.json", HERE / "results71.json"
WOMEN = "one-day cricket, women, nations and leagues"
PATHS = ("othercricket/odis_female", "newercricket/odms_female", "domesticcricket/rhf_female", "domesticcricket/wod_female", "domesticcricket/wcl_female")
CRICKET = (WOMEN, "one-day cricket, counties and lower nations, men", "T20 cricket, clubs, women")
REST = tuple(k for k in echo.NAMES if k not in CRICKET)
NAMES = (*CRICKET, *REST)
SIZES, AFTER, WINDOWS = {**dict.fromkeys(CRICKET, (400, 700, 1000)), **dict.fromkeys(REST, (400, 1000, 2500))}, 600, 8
WIDER = getattr(scores, "WIDER", None)  # Gone since.


@lru_cache(4)
def games(name):
    if name != WOMEN:
        return echo.games(name)
    held = {r[0].contest.event: r[:2] for r in enough._cricket(*PATHS)}  # Some games are in two of the files.
    return [Scored(g, float(held[g.contest.event][1])) for g in _tidy([g for g, _ in held.values()])]


def jobs():
    out, rng = [], np.random.default_rng(666)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES[name]:
            after = min(AFTER, n - size)
            if after >= 250:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted((g._replace(line=None, counted=None) for g in games(name)[at:at + size + after]), key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    ways = {}
    for way, wider in (("before", None), ("spread", WIDER)):
        scores.WIDER = wider
        ways[way], _ = _ahead(some, size)
    used = scores.fit(past).sport.wider
    totals = np.array([g.total for g in past])

    def lost(t, came, shares):
        bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in shares]
        chance = np.clip([t.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if came > b else 1 - p) for p, b in zip(chance, bars, strict=True)])

    out = {k: np.array([[lost(t, g.total, q) for q in ((0.3, 0.5, 0.7), np.arange(1, 10) / 10)] for t, g in zip(v, rest, strict=True)]) for k, v in ways.items()}
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week, used


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}
    for told_as, column in (("three bars", 0), ("nine bars", 1)):
        by = {}
        for k in NAMES:
            rows = [(job, [out["before"][:, column], out["spread"][:, column]], week) for job, out, week, _ in got if job[0] == k]
            by[k] = resampled(rows, 1, 0, SIZES[k], seed=666)

        def mean(names, by=by):
            return told(np.mean([by[k][0] for k in names]), np.mean([by[k][1] for k in names], axis=0))

        body[told_as] = {k: told(*v) for k, v in by.items()} | {"cricket": mean(CRICKET), "the other sports": mean(REST)}
    body["windows where it was used"] = {k: [sum(any(r[3]) for r in got if r[0][0] == k), sum(r[0][0] == k for r in got)] for k in NAMES}
    body["how much wider for a usual gap"] = {k: float(np.mean([r[3][0] for r in got if r[0][0] == k])) for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(wider=WIDER, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            print(f"{k:50}{len(games(k)):7}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W666")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W666 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W666 count is not reproduced")
