"""The tables of log.md from the losses that study.py kept.

    WHO_OUT=... python research/who/tables.py choose
"""

import gzip
import os
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT, WARM = Path(os.environ.get("WHO_OUT", ".data/who/out")), 0.3


def files(which):
    out = []
    for path in sorted(OUT.glob(f"{which}-*.pkl.gz")):
        with gzip.open(path) as f:
            out += pickle.load(f)
    return out


def judged(f):
    """The games before the season asked that the gate goes by."""
    at = np.arange(len(f["past"]))
    return f["past"] & f["told"] & (at >= int(WARM * f["past"].sum()))


def opened(f, name, need=1.0, wide=0.0):
    gain = (f["kept"]["side"] - f["kept"][name])[judged(f)]
    return gain.sum() > max(need, wide * gain.std() * np.sqrt(len(gain)))


def best(f, some):
    """The one of these variants that told the past best."""
    at = judged(f)
    return min(some, key=lambda n: f["kept"][n][at].sum())


def asked(f, name):
    """What each game asked lost more than from the sides alone. None is a shut gate."""
    at = ~f["past"] & f["told"]
    return np.zeros(at.sum()) if name is None else (f["kept"][name] - f["kept"]["side"])[at]


def table(every, pick, draws=2000, of=None):
    """The mean over games, then leagues, then sports, with intervals from weeks drawn anew within leagues."""
    leagues = defaultdict(list)
    for f in every:
        got = pick(f)
        if got is None:
            continue
        week = f["week"][~f["past"] & f["told"]]
        leagues[f["sport"], f["league"]].append((week, got))
    rng, held = np.random.default_rng(1), {}
    for key, some in leagues.items():
        week, d = (np.concatenate([x[i] for x in some]) for i in (0, 1))
        _, ix = np.unique(week, return_inverse=True)
        n = ix.max() + 1
        total, count = np.bincount(ix, d, n), np.bincount(ix, minlength=n)
        lots = rng.multinomial(n, np.full(n, 1 / n), draws)
        held[key] = d.mean(), (lots @ total) / (lots @ count), len(d)
    sports = defaultdict(list)
    for (sport, _), x in held.items():
        sports[sport].append(x)
    by = {s: (np.mean([x[0] for x in xs]), np.mean([x[1] for x in xs], 0)) for s, xs in sports.items()}
    all_over = np.mean([x[0] for x in by.values()]), np.mean([x[1] for x in by.values()], 0)
    told = lambda x: (x[0], *np.quantile(x[1], (0.025, 0.975)))  # noqa: E731
    return {"all": told(all_over), **{s: told(x) for s, x in by.items()}, **{k[1]: told(x) for k, x in held.items() if of}}


def show(name, t):
    cells = [f"{m * 1e4:+6.1f} [{a * 1e4:+.1f}, {b * 1e4:+.1f}]" if k in ("all",) else f"{k[:10]} {m * 1e4:+.1f}{'*' if a * b > 0 else ''}" for k, (m, a, b) in t.items()]
    print(f"{name:34}", "  ".join(cells), flush=True)


def gated(name, **how):
    return lambda f: asked(f, name if name in f["kept"] and opened(f, name, **how) else None)
