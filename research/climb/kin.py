"""W618: what other sports say of a new one. The design, each sport left out in turn."""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import begin, fit, replay, surprise
from statseye.presets import untuned

from . import newcomers, windows

SIZES, MOST = (100, 200, 400, 1000, 2500, 6000), 2000
WIDE, KEPT = Path(".data/climb/kin_wide.json"), Path(".data/climb/kin.json")
KNOWN = {"nba": ["nba-old"], "nfl": ["nfl"], "soccer": ["I1", "SP1", "N1", "P1", "B1", "T1", "G1", "SC0"],
         "hockey": ["nhl"], "baseball": ["mlb"], "tennis": ["atp-old", "wta-old"],
         "internationals": ["internationals"], "wnba": ["wnba"],
         "college basketball": ["college-basketball"], "college football": ["college-football"],
         "cricket": ["t20s", "ntb"]}
NAMES = ("noise", "cap", "home_drift", "out", "team sd", "team drift", "team carry")
AWAY = {"tennis", "cricket"}
"""Where nobody is at home."""


@lru_cache(3)
def games(league):
    if league in {k for ks in newcomers.NEW.values() for k in ks}:
        return newcomers.games(league)
    return windows.games((league, True))[0]


def numbers(s):
    free = adapt._free(s)
    return np.array([np.log(free[n][0](s)) if n in free else np.nan for n in NAMES])


def put(s, x):
    free = adapt._free(s)
    for n, v in zip(NAMES, x, strict=True):
        if n in free:
            s = free[n][1](s, float(np.exp(v)))
    return s


def wide(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, at, size = job
    rows = games(league)[at:at + size]
    s = begin(rows, home=sport not in AWAY)
    return sport, league, at, list(numbers(fit(rows, s, give=1.0, forget=400 if sport == "tennis" else None).settings))


def spread(n, size, many):
    if n < size:
        return [(0, n)]
    many = min(many, max(1, n // size))
    return [(int((n - size) * i / max(1, many - 1)), size) for i in range(many)]


def kin(found, out=None, pull=2.0, centre=1.0):
    """Where the sports' own numbers lie, and how they vary together, drawn towards none.

    ``centre`` is 1 for their mean and 0 for the cautious start that every sport has had.
    """
    by = {}
    for sport, _, _, x in found:
        if sport != out:
            by.setdefault(sport, []).append(x)
    x = np.array([np.nanmean(np.array(v, float), axis=0) if len(v) > 1 else np.array(v[0], float)
                  for v in by.values()])
    mean = np.nanmean(x, axis=0)
    mean = centre * mean + (1 - centre) * numbers(untuned(1.0, odds=False))
    d = np.where(np.isnan(x), 0.0, x - mean)
    n, cov = len(x), d.T @ d / (len(x) - (centre == 1))
    return mean, (n * cov + pull * np.diag(np.diag(cov))) / (n + pull)


def near(rows, s, mean, cov, *, weight=1.0, most=7, rounds=12, warm=0.2, forget=None, steps=()):
    """The settings likeliest given both these games and the other sports."""
    val, vec = np.linalg.eigh(cov)
    order = np.argsort(-val)[:most]
    way, skip = vec[:, order] * np.sqrt(val[order]), int(warm * len(rows))
    tries = 0

    def count(z):
        nonlocal tries
        tries += 1
        got = put(s, mean + way @ z)
        told = replay(rows, got, forget=forget)[0][skip:]
        return sum(surprise(g, f, steps) for g, f in told) + weight * float(z @ z) / 2, got

    z, size = np.zeros(len(order)), np.full(len(order), 0.7)
    best = count(z)
    for _ in range(rounds):
        for i in range(len(z)):
            for sign in (1, -1):
                y = z.copy()
                y[i] += sign * size[i]
                try:
                    got = count(y)
                except ValueError:  # Numbers no filter can have.
                    continue
                if got[0] < best[0] - 1e-9:
                    z, best = y, got
                    size[i] *= 1.5 * sign
                    break
            else:
                size[i] /= 2.5
        if np.abs(size).max() < 0.1:
            break
    return best[1], tries


WAYS = {f"{c} {w} {m}": dict(centre=c, weight=w, most=m) for c, w, m in (
    (1.0, 1.0, 4), (0.5, 1.0, 4), (0.0, 1.0, 4), (0.0, 1.0, 7), (0.0, 2.0, 4), (0.5, 2.0, 4), (0.0, 1.0, 3))}


def trial(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    found = json.loads(WIDE.read_text())
    forget = 400 if sport == "tennis" else None
    part = games(league)[at:at + size + after]
    learn = part[:size]
    s = begin(learn, home=sport not in AWAY)
    count = lambda x: float(np.mean([surprise(g, f) for g, f in replay(part, x, forget=forget)[0][size:]]))  # noqa: E731
    base = count(s)
    out = dict(sport=sport, league=league, size=size, at=at, base=base,
               today=count(fit(learn, s, forget=forget).settings) - base,
               mean=count(put(s, kin(found, out=sport)[0])) - base)
    for name, v in WAYS.items():
        v = dict(v)
        steps = (-s.scale / 2, s.scale / 2) if v.pop("margins", False) and windows.varied(learn) else ()
        mean, cov = kin(found, out=sport, centre=v.pop("centre"))
        got, tries = near(learn, s, mean, cov, forget=forget, steps=steps, **v)
        out[name], out[name + " tries"] = count(got) - base, tries
    return out


def table(got):
    print("size    ", "  ".join(f"{w:>16}" for w in ("today", "mean", *WAYS)))
    for z in SIZES:
        line = []
        for w in ("today", "mean", *WAYS):
            by = {}
            for r in got:
                if r["size"] == z:
                    by.setdefault(r["sport"], []).append(r[w])
            m = [np.mean(v) for v in by.values()]
            line.append(f"{1e4 * np.mean(m):+6.0f} ({1e4 * max(m):+5.0f})")
        print(f"{z:6}  ", "  ".join(f"{x:>16}" for x in line))


if __name__ == "__main__":
    if sys.argv[1] == "wide":
        jobs = [(s, k, at, size) for s, ks in KNOWN.items() for k in ks
                for at, size in spread(len(games(k)), 6000, 4 if len(ks) == 1 else 2)]
        with ProcessPoolExecutor(18) as pool:
            got = list(pool.map(wide, jobs))
        WIDE.write_text(json.dumps(got))
        print(" " * 20, NAMES)
        for sport in KNOWN:
            x = np.array([r[3] for r in got if r[0] == sport], float)
            print(f"{sport:20}", np.round(np.exp(np.nanmean(x, axis=0)), 3), len(x))
        mean, cov = kin(got)
        print("mean", np.round(np.exp(mean), 3), "\nsd", np.round(np.sqrt(np.diag(cov)), 2))
    elif sys.argv[1] == "design":
        jobs = []
        for sport, ks in KNOWN.items():
            for k in ks:
                n = len(games(k))
                for z in SIZES:
                    after = MOST if n > z + MOST else min(MOST, n - z)
                    if after < 400:
                        continue
                    for i in range(m := min(4 if len(ks) == 1 else 2 if len(ks) == 2 else 1, max(1, n // (z + after)))):
                        jobs.append((sport, k, z, int((n - z - after) * i / max(1, m - 1)), after))
        print(len(jobs), "windows", flush=True)
        with ProcessPoolExecutor(18) as pool:
            got = list(pool.map(trial, sorted(jobs, key=lambda j: -j[2])))
        KEPT.write_text(json.dumps(got))
        table(got)
        for w in ("today", *WAYS):
            print(w)
            for k in KNOWN:
                line = [[r[w] for r in got if r["sport"] == k and r["size"] == z] for z in SIZES]
                print(f"  {k:19}", "  ".join(f"{1e4 * np.mean(x):+5.0f}" if x else "    ." for x in line))
