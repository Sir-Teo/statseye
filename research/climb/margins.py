"""W667: margins grow with the root of how much is expected to be scored. See plan64.md.

    python -m research.climb.margins counts
    python -m research.climb.margins freeze
    python -m research.climb.margins score     # once
    python -m research.climb.margins verify
"""

import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye import scores
from statseye.adapt import surprise

from . import echo, spread
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen64.json", HERE / "results72.json"
SPORTS = {k: ((spread.WOMEN, *v) if k == "cricket" else tuple(v)) for k, v in echo.SPORTS.items()}
NAMES = tuple(k for v in SPORTS.values() for k in v)
SIZES, AFTER, WINDOWS = (100, 400, 1000, 2500), 600, 8
GROWS = scores.GROWS
WHAT = ("beating a margin", "who wins")


def jobs(names=NAMES, games=spread.games, windows=WINDOWS):
    out, rng = [], np.random.default_rng(667)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 250:
                room = n - size - after
                many = min(windows, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def _ahead(some, size):
    """Forecasts of the games after the first, each from what was out by then, and whether margins were let grow."""
    asked = some[size].game.contest.at
    found = scores.fit([g for g in some[:size] if g.game.ready <= asked])
    model, waiting, out = found.model(), sorted((g for g in some if g.game.ready > asked), key=lambda g: (g.game.ready, g.game.contest.event)), []
    for g in some[size:]:
        while waiting and waiting[0].game.ready <= g.game.contest.at:
            model.learn(waiting.pop(0))
        out.append(model.forecast(g.game.contest).winner)
    return out, found.sport.grows


def one(job, games=spread.games):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted((g._replace(line=None, counted=None) for g in games(name)[at:at + size + after]), key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    bars = np.floor(np.quantile([g.game.margin for g in past], (0.1, 0.2, 0.3, 0.7, 0.8, 0.9))) + 0.5

    def lost(f, g):
        chance = np.clip([f.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if g.margin > b else 1 - p) for p, b in zip(chance, bars, strict=True)]), surprise(g, f)

    out, used = [], False
    for grows in (None, GROWS):
        scores.GROWS = grows
        ways, used = _ahead(some, size)
        out.append(np.array([lost(f, g.game) for f, g in zip(ways, rest, strict=True)]))
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week, bool(used)


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}
    for column, what in enumerate(WHAT):
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in NAMES:
                if rows := [(job, [x[:, column] for x in out], week) for job, out, week, _ in got if job[0] == k and job[1] in sizes]:
                    by[k] = resampled(rows, 1, 0, sizes, seed=667)

            def mean(some):
                return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

            sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in SPORTS.items() if any(k in by for k in ks)}
            body[f"{what}, {sized}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
            body[f"{what} by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["windows where margins grew"] = {k: [sum(r[3] for r in got if r[0][0] == k), sum(r[0][0] == k for r in got)] for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(grows=GROWS, shares=list(scores.SHARES), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            print(f"{k:50}{len(spread.games(k)):7}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W667")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W667 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W667 count is not reproduced")
