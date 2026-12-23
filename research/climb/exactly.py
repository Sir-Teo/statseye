"""W668: one table of every score of a game, with where scores land learned from past games. See plan65.md.

    python -m research.climb.exactly counts
    python -m research.climb.exactly freeze
    python -m research.climb.exactly score     # once
    python -m research.climb.exactly verify
"""

import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import lgamma
from pathlib import Path

import numpy as np

from statseye import exact, scores

from . import margins, spread
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen65.json", HERE / "results73.json"
SPORTS = {k: v for k, v in margins.SPORTS.items() if k != "cricket"}  # A margin there is not of the same runs.
NAMES = tuple(k for v in SPORTS.values() for k in v)
SIZES, AFTER, WINDOWS = margins.SIZES, 600, 6
SHARES = (0.1, 0.2, 0.3, 0.7, 0.8, 0.9)
FAR = 1e-9
"""No score is taken to be less likely than this, by any of the ways."""
RHOS = np.linspace(-0.2, 0.2, 41)
WHAT = {"exact score, against the two forecasts apart": (3, 0), "exact score, against Poisson": (3, 1), "exact score, against Dixon and Coles": (3, 2),
        "beating a margin, against the margin's own forecast": (5, 4), "points of a side, against the two forecasts apart": (7, 6), "beating a total, against a normal start": (9, 8)}


def jobs(names=NAMES, games=spread.games, windows=WINDOWS):
    out, rng = [], np.random.default_rng(668)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 250:
                room = n - size - after
                many = min(windows, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def _forecasts(model, games):
    """What is told of each game, from what was out by then."""
    waiting, out = sorted(games, key=lambda g: (g.game.ready, g.game.contest.event)), []
    for g in games:
        while waiting and waiting[0].game.ready <= g.game.contest.at:
            model.learn(waiting.pop(0))
        out.append(model.forecast(g.game.contest))
    return out


def _apart(table, f):
    """The chance of each margin times that of each total, as both are told today."""
    ends = np.arange(2 * table.low - 1, 2 * table.high + 1) + 0.5
    total = np.maximum(np.diff([1 - f.total.above(x) for x in ends]), exact.LEAST)[table.total - 2 * table.low]
    ks = np.arange(table.low - table.high - 1, table.high - table.low + 1)
    level = f.winner.level
    beaten = np.array([f.winner.above(level if k == 0 else -level if k == -1 else k + 0.5) for k in ks])
    out = (np.maximum(beaten[:-1] - beaten[1:], 0) + exact.LEAST)[table.margin - ks[0] - 1] * total
    return out / out.sum()


def _poisson(table, f):
    """Each side by itself, as counts go, from what it is expected to score."""
    out = 0.0
    for points, mean in ((table.home, f.score[0]), (table.away, f.score[1])):
        mean, held = max(mean, 0.03 * f.total.mean), np.array([lgamma(k + 1) for k in range(table.high + 1)])
        out = out + points * np.log(mean) - mean - held[points]
    return np.exp(out)


def _low(table, f):
    """Where the four lowest scores are, and what each is moved by for a rho of one (Dixon and Coles, 1997)."""
    x, y = (max(s, 0.03 * f.total.mean) for s in f.score)
    h, a = table.home, table.away
    return np.select([(h == 0) & (a == 0), (h == 0) & (a == 1), (h == 1) & (a == 0), (h == 1) & (a == 1)], [-x * y, x, y, -1.0], 0.0)


def one(job, games=spread.games):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted((g._replace(line=None, counted=None) for g in games(name)[at:at + size + after]), key=lambda g: (g.game.contest.at, g.game.contest.event))
    asked = some[size].game.contest.at
    past, rest = [g for g in some[:size] if g.game.ready <= asked], some[size:]
    if len(past) < size / 2:
        return None
    found = scores.fit(past)
    lands = exact.learn(found)
    table, model = lands.table, found.model()
    inside = {g.game.contest.event for g in past}
    waiting, ahead = sorted((g for g in some if g.game.contest.event not in inside), key=lambda g: (g.game.ready, g.game.contest.event)), []
    for g in rest:
        while waiting and waiting[0].game.ready <= g.game.contest.at:
            model.learn(waiting.pop(0))
        ahead.append(model.forecast(g.game.contest))

    def came(g):
        return int(g.total + g.game.margin) // 2, int(g.total - g.game.margin) // 2

    def cell(h, a):
        return (h - table.low) * (table.high - table.low + 1) + a - table.low if max(h, a) <= table.high and min(h, a) >= table.low else None

    rho = 0.0
    if table.low == 0 and np.mean([g.total for g in past]) < 15:  # As for football. Elsewhere it is Poisson alone.
        skip = int(scores.WARM * len(past))
        before = _forecasts(scores.Scores(found.winner.settings, found.sport), past)[skip:]
        moved = np.array([_low(table, f)[cell(*came(g))] for f, g in zip(before, past[skip:], strict=True)])
        rho = float(RHOS[np.argmax([np.log(np.maximum(1 + r * moved, 0.01)).sum() for r in RHOS])])
    sides = np.array([came(g) for g in past])
    total_bars = np.floor(np.quantile([g.total for g in past], SHARES)) + 0.5
    margin_bars = np.floor(np.quantile([g.game.margin for g in past], SHARES)) + 0.5
    side_bars = np.floor(np.quantile(sides, SHARES)) + 0.5

    def bars(chances, value, at):
        p = np.clip(chances, 1e-6, 1 - 1e-6)
        return -np.log(np.where(value > at, p, 1 - p)).mean()

    scores.LEANS = False  # The only thing this moves is how totals spread.
    try:
        normal = scores.fit(past).sport.shape
    finally:
        scores.LEANS = True
    out = []
    for f, g in zip(ahead, rest, strict=True):
        (h, a), new, old, plain = came(g), lands.of(f).chances, _apart(table, f), _poisson(table, f)
        coles = plain * np.maximum(1 + rho * _low(table, f), 0.01) if rho else plain
        i = cell(h, a)
        row = [-np.log(max(p[i], FAR) if i is not None else FAR) for p in (old, plain, coles / coles.sum(), new)]
        row += [bars([f.winner.above(b) for b in margin_bars], g.game.margin, margin_bars), bars([new[table.margin > b].sum() for b in margin_bars], g.game.margin, margin_bars)]
        row += [(bars([p[table.home > b].sum() for b in side_bars], h, side_bars) + bars([p[table.away > b].sum() for b in side_bars], a, side_bars)) / 2 for p in (old, new)]
        row += [bars([t.above(b) for b in total_bars], g.total, total_bars) for t in (replace(f.total, shape=normal), f.total)]
        out.append(row)
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, np.array(out), week


def measure(names=NAMES, sports=SPORTS, games=spread.games, windows=WINDOWS):
    from functools import partial

    with ProcessPoolExecutor(12) as ran:
        got = sorted((r for r in ran.map(partial(one, games=games), sorted(jobs(names, games, windows), key=lambda j: -j[1])) if r), key=lambda r: (names.index(r[0][0]), r[0][1:]))
    body = {}
    for what, (new, old) in WHAT.items():
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in names:
                if rows := [(job, [x[:, old], x[:, new]], week) for job, x, week in got if job[0] == k and job[1] in sizes]:
                    by[k] = resampled(rows, 1, 0, sizes, seed=668)

            def mean(some):
                return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

            sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in sports.items() if any(k in by for k in ks)}
            body[f"{what}, {sized}"] = {str(k): told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
            body[f"{what} by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["mean loss of the exact score: apart, Poisson, Dixon and Coles, the table"] = {str(k): np.mean([x[:, :4].mean(0) for j, x, _ in got if j[0] == k], axis=0).tolist() for k in names}
    body["counted"] = {str(k): sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def settings():
    return dict(sure=exact.SURE, sweeps=exact.SWEEPS, most=exact.MOST, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = spread.games(k)
            whole = np.mean([(g.total + g.game.margin) % 2 == 0 and abs(g.game.margin) <= g.total for g in some])
            print(f"{k:50}{len(some):7} {whole:.4f}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W668")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W668 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W668 count is not reproduced")
