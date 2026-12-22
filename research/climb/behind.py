"""W643: a game is known by what came after it as well as by what came before.

    python -m research.climb.behind counts
    python -m research.climb.behind freeze
    python -m research.climb.behind score     # once
    python -m research.climb.behind verify

``statseye.adapt.fit`` finds what a game's numbers are worth by how strong its sides were. Up to W642
that was read from the games before it. Three are compared: no other numbers, the way of W641, and
this one. It missed, and ``fit`` is as it was. ``both`` is all there is of it.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from math import exp, sqrt
from pathlib import Path
from time import process_time

import numpy as np

from statseye import adapt
from statseye._rerun import Rerun, plan
from statseye.adapt import fit, replay, surprise
from statseye.skill import BEND, Box

from . import lent, shown
from .newcomers import _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen41.json", HERE / "results45.json"
SIZES = (100, 200, 400, 1000, 2500)
NEW = {"MLB, 1960 to 2004": ("mlb-old",), "Australian football, 1960 to 1989": ("afl-old",),
       "men's tennis challengers": ("challengers",), "women's tennis qualifying and 125s": ("qualifying",),
       "other one-day cricket": ("newercricket/odms_male",)}
KNOWN = {k: (k,) for k in ("nfl", "nba", "wnba", "mbb", "wbb", "nhl", "cfb", "mlb", "afl", "atp", "wta", "div1", "div2", "div3")}
"""Leagues used to find this, in windows that lie elsewhere than those scored before."""


HOLD, CLEAR = 30.0, 2.0


class Fair(Rerun):
    """The past once more, where what each game showed may be given, or not a number for its margin alone."""

    given = None

    def shown(self, s):
        if self.given is None:
            return super().shown(s)
        full, alone = np.isfinite(self.given), s.cap * np.tanh(np.array([g.margin for g in self.asked]) / s.scale / s.cap)
        return np.where(full, self.given, alone).tolist(), np.where(full, s.noise**2, s.box.alone**2).tolist()


def both(s, games, skip, _, rounds, parts=0):
    """In place of ``adapt._boxed``, and with fewer steps to it. How strong each side was is known from
    the games before, and as well from those after, all of them past by now. One regression finds the
    weights by which a game's own numbers tell that best. With ``parts`` each part of the past is judged
    by weights found on the others, as W644 has it."""
    names = sorted({n for g in games for n in g.measures or ()})
    table = np.array([[(g.measures or {}).get(n, np.nan) for n in names] for g in games], float).reshape(len(games), -1)
    table[~np.isfinite(table)] = np.nan
    usual = []
    for x in table.T:
        size = np.abs(x[np.isfinite(x) & (x != 0)])
        often = np.isfinite(x).mean() >= 0.5 and len(size) > 0
        size = size[size <= adapt.FREAK * np.median(size)] if often else size
        usual.append(sqrt(float(size @ size) / np.isfinite(x).sum()) if often else 0.0)
    names, table = [n for n, u in zip(names, usual, strict=True) if u], table[:, [u > 0 for u in usual]]
    usual, full = np.array([u for u in usual if u]), np.isfinite(table).all(1)
    if not names or full.sum() < adapt.LEAST / 2:
        return None
    quick, ahead, after = Fair(games), [], []
    before = quick.loss(s, skip)
    quick.loss(s, 0, ahead)
    turned = [g._replace(contest=replace(g.contest, at=-g.ready), ready=-g.contest.at) for g in games]
    plan(turned).loss(replace(s, kinds={k: replace(v, new=0.0, meet=0.0) for k, v in s.kinds.items()}), 0, after)
    known = np.array(ahead)
    known[sorted(range(len(games)), key=lambda i: (turned[i].contest.at, turned[i].contest.event))] += after
    known, margin = known[full] / 2, np.array([g.margin for g in games], float)[full]
    also = BEND * np.tanh(table[full] / usual / BEND)
    free, tries, rows = adapt._free(s), 3, np.flatnonzero(full)
    part = rows * parts // len(games)

    def weigh(seen, known):
        """The margin's own worth is free. That of the others is held back, less with more games."""
        hold = np.diag([1e-6 * len(known)] + [HOLD * len(names)] * len(names))
        w = np.linalg.solve(seen.T @ seen + hold, seen.T @ known)
        along = float(known @ seen @ w)
        if along <= 0:
            raise ValueError("these numbers say nothing of strength")
        return w * (float(known @ seen[:, 0]) / along)  # On the same footing as the margin.

    def count(at):
        nonlocal tries
        tries += 1
        x = s
        for name, way in zip(adapt.NAMES, adapt.WAYS[0], strict=True):  # The first of the ways in which sports differ.
            if at[0] and name in free:
                x = free[name][1](x, free[name][0](s) * exp(at[0] * way))
        seen = np.column_stack([x.cap * np.tanh(margin / x.scale / x.cap), also])
        w = weigh(seen, known)
        x = replace(x, box=Box(float(w[0]), {n: (float(v), float(u)) for n, v, u in zip(names, w[1:], usual, strict=True)}, s.noise))
        if parts:
            quick.given = np.full(len(games), np.nan)
            for p in range(parts):
                quick.given[rows[part == p]] = seen[part == p] @ weigh(seen[part != p], known[part != p])
        loss = quick.loss(x, skip)
        return loss + adapt.CARE * at[0] ** 2 / 2, loss, x

    try:
        _, loss, found = adapt._search(count, [0.7], 0.1, rounds)[1]
    except ValueError:
        return None
    return (found, loss, tries) if before - loss > CLEAR else (s, before, tries)


@lru_cache(8)
def games(k):
    if not k.endswith("-old"):
        return lent.games(k)
    out = shown.major("1960", "2004") if k == "mlb-old" else shown.australian("1960", "1989")
    held = {g.contest.event: g.measures for g in out}
    return [g._replace(measures=held[g.contest.event]) for g in _tidy(out)]


def jobs():
    out = [(name, size, at, after, k) for name, some in NEW.items() for k in some for size in SIZES
           for at, after in lent.spread(len(games(k)), size)]
    for k in KNOWN:
        n = len(games(k))
        for size in SIZES[2:]:
            after = min(1000, max(300, size))
            room = n - size - after
            if room >= 3 * after:
                out += [(k, size, int(room * x), after, k) for x in (0.09, 0.41, 0.59, 0.91)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    part = games(k)[at:at + size + after]
    past, now, took, some = part[:size], adapt._boxed, [], []
    for what in ("none", "before", "now"):
        adapt._boxed = both if what == "now" else now
        began = process_time()
        some.append(fit(past if what != "none" else [g._replace(measures=None) for g in past]).settings)
        took.append(process_time() - began)
    adapt._boxed = now
    lost = [np.array([surprise(g, f) for g, f in replay(part, s)[0][size:]]) for s in some]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, [bool(s.box) for s in some[1:]], took


def summed(got, groups, sizes, old):
    by = {k: resampled([r[:3] for r in got if r[0][0] == k], 2, old, sizes, seed=643) for k in groups
          if any(r[0][0] == k and r[0][1] in sizes for r in got)}
    return {k: told(*v) for k, v in by.items()} | {"mean": told(
        np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for groups, name in ((NEW, "new"), (KNOWN, "known")):
        sizes = SIZES if groups is NEW else SIZES[2:]
        body[f"{name}, beside none"] = summed(got, groups, sizes, 0)
        body[f"{name}, beside the way of W641"] = summed(got, groups, sizes, 1)
        for s in sizes:
            body[f"{name}, beside none, {s} games"] = summed(got, groups, (s,), 0)
            body[f"{name}, beside the way of W641, {s} games"] = summed(got, groups, (s,), 1)
    every = (*NEW, *KNOWN)
    body["switched on before, now, windows"] = {k: [*(sum(r[3][i] for r in got if r[0][0] == k) for i in (0, 1)),
                                                    sum(r[0][0] == k for r in got)] for k in every}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in every}
    return body, {s: [round(float(np.mean([r[4][w] for r in got if r[0][1] == s])), 3) for w in range(3)] for s in SIZES}


def settings():
    return dict(hold=HOLD, clear=CLEAR, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, k in dict.fromkeys((j[0], j[4]) for j in rows):
            g, own = games(k), [j[1] for j in rows if j[4] == k]
            print(name, "|", k, len(g), "games", g[0].contest.season, "to", g[-1].contest.season, {s: own.count(s) for s in SIZES},
                  next(x.measures for x in g if x.measures))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W643")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        shown.show(body, took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W643 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W643 count is not reproduced")
