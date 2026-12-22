"""W609: one fair chance from many prices of a soccer match.

The win, draw and loss prices of the average bookmaker and of Pinnacle, and the handicap and
goals markets of the average bookmaker. The last two are turned into win, draw and loss by the
goals of a Poisson pair that gives those prices. All are pooled in log chances, with weights
fitted on Germany, England and France.
"""

import csv
import sys
from datetime import datetime
from functools import lru_cache
from math import exp, factorial
from pathlib import Path

import numpy as np

from . import data
from .blend import interval

HERE = Path(__file__).parent
TUNED, HELD = ("D1", "E0", "F1"), ("I1", "SP1", *data.MORE)
GOALS = 11


def files(league):
    from research.universal.fetch import sources

    found = [(s, p) for _, p, d, s in sources() if d == league]
    return sorted(found) or [(p.stem.split("-")[1], p) for p in sorted(
        (data.ROOT / "extra/leagues").glob(f"{league}-*.csv"))]


def fair(prices):
    try:
        raw = [1 / float(v) for v in prices]
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return tuple(v / sum(raw) for v in raw) if 0.95 < sum(raw) < 1.35 else None


@lru_cache(100_000)
def scores(home, away):
    a, b = (np.array([exp(-m) * m**k / factorial(k) for k in range(GOALS)]) for m in (home, away))
    return np.outer(a, b)


GAP = np.subtract.outer(np.arange(GOALS), np.arange(GOALS))
SUM = np.add.outer(np.arange(GOALS), np.arange(GOALS))


def covered(grid, line):
    """The home side's fair share of a handicap bet, half bets and money back included."""
    won = lost = 0.0
    for part in ({line} if (4 * line) % 2 == 0 else {line - 0.25, line + 0.25}):
        won += grid[part + GAP > 0].sum()
        lost += grid[part + GAP < 0].sum()
    return won / (won + lost)


def implied(over, line, cover):
    """Win, draw and loss of the Poisson pair with this chance of three goals and this handicap."""
    lo, hi = 0.3, 8.0
    for _ in range(30):  # The total alone decides the chance of three goals or more.
        total = (lo + hi) / 2
        less = exp(-total) * (1 + total + total**2 / 2)
        lo, hi = (total, hi) if 1 - less < over else (lo, total)
    lo, hi = 0.02, 0.98
    for _ in range(18):
        share = (lo + hi) / 2
        lo, hi = (share, hi) if covered(scores(total * share, total * (1 - share)),
                                        line) < cover else (lo, share)
    grid = scores(total * share, total * (1 - share))
    out = np.array([grid[GAP < 0].sum(), grid[GAP == 0].sum(), grid[GAP > 0].sum()])
    return tuple(out / out.sum())


def games(league, key=None):
    if league not in TUNED and key != data.KEY:
        raise PermissionError("these leagues are scored once")
    out = []
    for season, path in files(league):
        with path.open(encoding="utf-8-sig", errors="replace") as rows:
            for r in csv.DictReader(rows):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                day = datetime.strptime(r["Date"], "%d/%m/%Y").toordinal()
                g = dict(week=(league, season, day // 7), y="ADH".index(r["FTR"]))
                for name, c, cap in (("early", "", ""), ("close", "C", "C")):
                    mean = fair(r.get(f"Avg{c}{k}") for k in "ADH")
                    sharp = fair(r.get(f"PS{c}{k}") for k in "ADH")
                    goals = fair((r.get(f"Avg{c}<2.5"), r.get(f"Avg{c}>2.5")))
                    hand = fair((r.get(f"Avg{cap}AHA"), r.get(f"Avg{cap}AHH")))
                    line = r.get("AHCh" if c else "AHh")
                    if mean is None:
                        break
                    other = implied(goals[1], float(line), hand[1]) if goals and hand and line else None
                    g[name] = np.log(np.array([mean, sharp or mean, other or mean]))
                    g[name + " has"] = sharp is not None, other is not None
                else:
                    out.append(g)
    return out


def chances(x, w):
    """``x`` is games by sources by outcomes, in log chances. The last weight is for a draw."""
    z = np.tensordot(x, w[:-1], axes=(1, 0))
    z[:, 1] += w[-1]
    z -= z.max(1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(1, keepdims=True)


def fit(x, y, rounds=25):
    """The weights of the pool, by Newton's method, and their standard errors."""
    n, k, _ = x.shape
    f = np.concatenate([x, np.tile([[[0.0, 1.0, 0.0]]], (n, 1, 1))], 1)
    w = np.zeros(k + 1)
    w[0] = 1.0
    for _ in range(rounds):
        p = chances(x, w)
        mean = np.einsum("nko,no->nk", f, p)
        slope = (f[np.arange(n), :, y] - mean).sum(0)
        info = np.einsum("nko,no,njo->kj", f, p, f) - mean.T @ mean
        w = w + np.linalg.solve(info, slope)
    return w, np.sqrt(np.diag(np.linalg.inv(info)))


def loss(p, y):
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-9, 1))


SETS = {"average": [0], "+ sharp": [0, 1], "+ goals": [0, 2], "all": [0, 1, 2]}


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        held = [g for k in TUNED for g in games(k)]
        y = np.array([g["y"] for g in held])
        season = np.array([g["week"][1] for g in held])
        week = [(None, None, None, g["week"]) for g in held]
        for when in ("early", "close"):
            x = np.array([g[when] for g in held])
            print(when, len(held), "raw", {n: round(loss(np.exp(x[:, i]), y).mean(), 5) for i, n in
                                           enumerate(("average", "sharp", "goals"))})
            left = {}
            for name, use in SETS.items():
                out = np.zeros(len(y))
                for s in sorted(set(season)):  # Each season by weights from the others.
                    w, _ = fit(x[season != s][:, use], y[season != s])
                    out[season == s] = loss(chances(x[season == s][:, use], w), y[season == s])
                left[name] = out
                w, se = fit(x[:, use], y)
                d = out - left["average"]
                print("  ", name, round(out.mean(), 5), "less average", round(d.mean(), 5),
                      [round(v, 5) for v in interval(week, d)], "weights", w.round(2), "se", se.round(2))
