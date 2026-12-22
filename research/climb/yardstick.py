"""W617 and W618, looked at after the count: the same windows beside a tuned Elo and beside
FiveThirtyEight's."""

import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor
from math import log
from pathlib import Path

import numpy as np

from statseye.adapt import fit

from . import relations
from .blend import interval
from .newcomers import ROOT, begin, games, jobs
from .selftune import replay, settle, surprise

RESULT = Path(__file__).parent / "yardstick.json"


def elo(part, k, home, carry, wide):
    """Chances of the home side from ratings moved by each result, by its margin where ``wide``."""
    rate, out, season, wait = {}, [], None, []
    for g in part:
        c = g.contest
        if c.season != season:
            rate, season = {t: carry * r for t, r in rate.items()}, c.season
        while wait and wait[0][0] <= c.at:
            _, a, b, by = wait.pop(0)
            rate[a], rate[b] = rate.get(a, 0) + by, rate.get(b, 0) - by
        (a,), (b,) = c.home, c.away
        gap = rate.get(a, 0) - rate.get(b, 0) + (0 if c.neutral else home)
        p = 1 / (1 + 10 ** (-gap / 400))
        out.append(p)
        y = 0.5 if not g.margin else float(g.margin > 0)
        lead = gap if g.margin > 0 else -gap
        size = log(abs(g.margin) + 1) * 2.2 / (max(-1000, lead) * 0.001 + 2.2) if wide else 1.0
        wait.append((g.ready, a, b, k * size * (y - p)))
    return np.clip(np.array(out), 1e-6, 1 - 1e-6)


def loss(p, part):
    y = np.array([0.5 if not g.margin else float(g.margin > 0) for g in part])
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def tuned(learn, home):
    """The best of a search over its three numbers and both forms, on the games that found ours."""
    skip, best = len(learn) // 5, None
    for wide in (False, True):
        at, step = [np.log(20.0), 60.0 if home else 0.0, 0.75], [0.7, 30.0 if home else 0.0, 0.15]
        count = lambda v, w=wide: loss(elo(learn, np.exp(v[0]), v[1], v[2], w), learn)[skip:].mean()  # noqa: E731
        now = count(at)
        for _ in range(14):
            for i in range(3):
                for way in (1, -1):
                    v = list(at)
                    v[i] += way * step[i]
                    v[2] = min(1.0, max(0.0, v[2]))
                    if step[i] and (x := count(v)) < now:
                        at, now = v, x
                        break
                else:
                    step[i] /= 2
        if best is None or now < best[0]:
            best = now, (np.exp(at[0]), at[1], at[2], wide)
    return best[1]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    home = sport != "cricket"
    return beside(games(league)[at:at + size + after], size, league, home,
                  lambda learn: settle(learn, begin(learn, home=home)), job)


def beside(part, size, league, home, find, job=None):
    learn, late = part[:size], part[size:]
    told = replay(part, find(learn))[0][size:]
    keep = np.array([g.margin != 0 for g in late])  # A draw is no question an Elo answers.
    ours = np.array([surprise(g, f) if not f.level else
                     -log((f.chances[-1] if g.margin > 0 else f.chances[0]) / (f.chances[0] + f.chances[-1]))
                     for g, f in told if g.margin])
    v = tuned(learn, home)
    theirs = loss(elo(part, *v), part)[size:][keep]
    week = [(league, int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7))
            for g, k in zip(late, keep, strict=True) if k]
    return job or (league, size), ours, theirs, week, [g.contest.event for g, k in zip(late, keep, strict=True) if k]


def kin(job):
    """The same for the windows of W618, where what ships is asked with no start."""
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after = job
    home = "cricket" not in sport
    return beside(relations.games(sport)[at:at + size + after], size, sport, home,
                  lambda learn: fit(learn, home=home).settings)


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, jobs()))
        more = list(pool.map(kin, relations.jobs()))
    body = {}
    for sport in dict.fromkeys(r[0][0] for r in got):
        some = [r for r in got if r[0][0] == sport]
        a, b = (np.concatenate([r[i] for r in some]) for i in (1, 2))
        w = [(None, None, None, x) for r in some for x in r[3]]
        body[sport] = dict(games=len(a), found=float(a.mean()), elo=float(b.mean()),
                           delta=float((a - b).mean()), interval=interval(w, a - b))
    with (ROOT / "nbaelo/nbaallelo.csv").open(encoding="utf8") as f:
        said = {r["game_id"]: (float(r["forecast"]), r["game_result"] == "W")
                for r in csv.DictReader(f) if r["_iscopy"] == "0"}
    some = [r for r in got if r[0][0] == "nba to 2015"]
    a = np.concatenate([r[1] for r in some])
    b = np.array([-log(p if won else 1 - p) for r in some for p, won in (said[e] for e in r[4])])
    w = [(None, None, None, x) for r in some for x in r[3]]
    body["nba beside FiveThirtyEight's Elo"] = dict(
        games=len(a), found=float(a.mean()), elo=float(b.mean()), delta=float((a - b).mean()),
        interval=interval(w, a - b))
    for sport in relations.SPORTS:
        for name, sizes in (("under 1000", (100, 200, 400)), ("1000 and more", (1000, 2500, 6000))):
            some = [r for r in more if r[0][0] == sport and r[0][1] in sizes]
            a, b = (np.concatenate([r[i] for r in some]) for i in (1, 2))
            w = [(None, None, None, x) for r in some for x in r[3]]
            body[f"{sport}, {name}"] = dict(games=len(a), found=float(a.mean()), elo=float(b.mean()),
                                            delta=float((a - b).mean()), interval=interval(w, a - b))
    RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    for k, r in body.items():
        print(f"{k:40}", r["games"], round(r["found"], 5), round(r["elo"], 5), round(r["delta"], 5),
              [round(x, 5) for x in r["interval"]])
