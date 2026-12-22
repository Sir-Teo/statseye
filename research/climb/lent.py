"""W642: a league with few games takes what its numbers are worth from a bigger one.

    python -m research.climb.lent counts
    python -m research.climb.lent freeze
    python -m research.climb.lent score     # once
    python -m research.climb.lent verify

``fitted(past, like)`` beside ``statseye.adapt.fit(past)``. Neither passed, so both live here and not in ``fit``. The bigger league's settings
are found from what it had played by then, and nothing later. Beside it, the search for what numbers
are worth, which now looks along one way and not four, against the one that was scored in W641.
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from math import exp, sqrt
from pathlib import Path
from time import process_time

import numpy as np

from statseye import adapt
from statseye._rerun import plan
from statseye.adapt import fit, replay, surprise
from statseye.skill import BEND, Box

from . import shown
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen40.json", HERE / "results44.json"
SIZES, MOST = (50, 100, 200, 400, 1000), 1000
HOLD, CLEAR = shown.HELD  # As ``fit`` had them then.
LENT, LEAST = 2500, 300
"""The bigger league's games that are learned from, the latest before, and how many it must have."""
PAIRS = {
    "men's tennis challengers, from the tour": (("challengers", "atp"),),
    "women's tennis qualifying and 125s, from the tour": (("qualifying", "wta"),),
    "men's T20 leagues, from county T20": tuple((k, "cricket/ntb_male") for k in (
        "cricket/bbl_male", "othercricket/psl_male", "othercricket/cpl_male", "othercricket/bpl_male", "domesticcricket/ssm_male")),
    "women's T20 leagues, from T20 between nations": tuple((k, "cricket/t20s_female") for k in (
        "othercricket/wbb_female", "domesticcricket/ssm_female", "domesticcricket/cec_female", "domesticcricket/wtb_female")),
    "one-day cups and women's one-day, from one-day between nations": tuple((k, "cricket/odis_male") for k in (
        "othercricket/odis_female", "domesticcricket/odc_male", "domesticcricket/rhf_female", "domesticcricket/wod_female")),
    "WNBA, from women's college basketball": (("wnba", "wbb"),),
    "NBA, from men's college basketball": (("nba", "mbb"),),
}
SOONER = ("nfl", "div1", "div2", "div3", "mbb", "wbb", "wnba", "nba", "nhl", "cfb", "mlb", "atp", "wta", "afl",
          "cricket/t20s_male", "cricket/t20s_female", "cricket/odis_male", "morecricket/sma_male")
"""For the shorter search, in windows that lie between those of W640 and W641."""


def boxed(s, games, skip, lost, rounds, like=None, own=True):
    """The settings with what the other numbers of a game are worth, if there are any that help,
    their loss, and how many were tried.

    How strong each side was is known before a game, as far as it is, from the games before. The
    weights are those by which a game's numbers tell that best: a side's strength is in them all,
    and the luck of the day is not in what was known before. One regression finds them.

    Those of ``like`` are taken as they are, unless past games speak clearly against them, and give
    way to the games' ``own`` where these are clearly better.
    """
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
    usual, free = np.array([u for u in usual if u]), adapt._free(s)
    best, tries = (s, lost(s, skip)), 1

    def moved(by):
        """The settings, moved along the first of the ways in which sports differ."""
        x = s
        for name, way in zip(adapt.NAMES, adapt.WAYS[0], strict=True):
            if by and name in free:
                x = free[name][1](x, free[name][0](s) * exp(by * way))
        return x

    if like and like.box and set(like.box.worth) <= set(names):
        def lent(at):
            nonlocal tries
            tries += 1
            x = moved(at[0])
            x = replace(x, noise=x.noise * like.noise / like.box.alone, box=replace(like.box, alone=s.noise))
            loss = lost(x, skip)
            return loss + adapt.CARE * at[0] ** 2 / 2, loss, x

        _, loss, x = adapt._search(lent, [0.7], 0.1, rounds)[1]
        if loss - best[1] < CLEAR:
            best = x, loss
    full = np.isfinite(table).all(1)
    full[:skip] = False
    if not own or not names or full.sum() < adapt.LEAST / 2:
        return *best, tries
    gaps: list[float] = []
    lost(s, 0, gaps)
    known, margin = np.array(gaps)[full], np.array([g.margin for g in games], float)[full]
    also = BEND * np.tanh(table[full] / usual / BEND)

    def count(at):
        nonlocal tries
        tries += 1
        x = moved(at[0])
        seen = np.column_stack([x.cap * np.tanh(margin / x.scale / x.cap), also])
        # The margin's own worth is free. That of the others is held back, less with more games.
        hold = np.diag([1e-6 * len(known)] + [HOLD * len(names) * exp(1.5 * at[1])] * len(names))
        w = np.linalg.solve(seen.T @ seen + hold, seen.T @ known)
        along = float(known @ seen @ w)
        if along <= 0:
            raise ValueError("these numbers say nothing of strength")
        w *= float(known @ seen[:, 0]) / along  # On the same footing as the margin.
        x = replace(x, box=Box(float(w[0]), {n: (float(v), float(u)) for n, v, u in zip(names, w[1:], usual, strict=True)}, s.noise))
        loss = lost(x, skip)
        return loss + adapt.CARE * at[0] ** 2 / 2 + at[1] ** 2 / 2, loss, x

    try:
        _, loss, x = adapt._search(count, [0.7, 1.0], 0.1, rounds)[1]
    except ValueError:
        return *best, tries
    return (x, loss, tries) if best[1] - loss > CLEAR else (*best, tries)


def fitted(past, like=None):
    """``fit(past)`` with the shorter search, and with ``like`` its weights to begin with."""
    past = sorted(past, key=lambda g: (g.contest.at, g.contest.event))
    skip, quick = int(0.2 * len(past)), plan(past)
    bare = fit([g._replace(measures=None) for g in past]).settings
    long = len(past) >= adapt.LEAST
    if not (long or like) or not any(g.measures for g in past):
        return bare
    return boxed(bare, past, skip, lambda s, skip=skip, gaps=None: quick.loss(s, skip, gaps), 12, like, long)[0]


def lower(tour):
    """Tennis below the tour, where the serve was counted. As ``shown.tennis``."""
    names = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "bpSaved", "bpFaced")
    day, out = {"Q1": 0, "Q2": 1, "Q3": 2, "R64": 1, "R32": 2, "R16": 3, "QF": 4, "SF": 5, "F": 6}, []
    for path in sorted((ROOT / "tennis").glob(f"{'atp_matches_qual_chall' if tour == 'atp' else 'wta_matches_qual_itf'}_2*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                sets = re.findall(r"(\d+)-(\d+)", r["score"])
                main = r["round"] not in ("Q1", "Q2", "Q3")
                if r["round"] not in day or not sets or re.search("[A-Za-z]", r["score"]) or not (r["w_svpt"] and r["l_svpt"]):
                    continue
                if tour == "atp" and not (main and r["tourney_level"] == "C"):
                    continue
                d, sign = r["tourney_date"], 1 if r["winner_id"] < r["loser_id"] else -1
                out.append(_game(f"{r['tourney_id']} {r['match_num']} {r['round']}", _day(f"{d[:4]}-{d[4:6]}-{d[6:]}") + 86400 * day[r["round"]],
                                 d[:4], *sorted((r["winner_id"], r["loser_id"])), True, sign * max(1, sum(int(a) - int(b) for a, b in sets)))
                           ._replace(measures={c: sign * (shown._num(r["w_" + c]) - shown._num(r["l_" + c])) for c in names}))
    held = {g.contest.event: g.measures for g in out}
    return [g._replace(measures=held[g.contest.event]) for g in _tidy(out)]


@lru_cache(12)
def games(k):
    return lower({"challengers": "atp", "qualifying": "wta"}[k]) if k in ("challengers", "qualifying") else shown.games.__wrapped__(k)


def before(k, at):
    """The latest games of a league that were out by then."""
    return [g for g in games(k) if g.ready <= at][-LENT:]


def spread(n, size, between=False):
    after = min(MOST, max(300, size))
    room = n - size - after
    if room < 0:  # A small league is scored on what it has, if that is a hundred games.
        after, room = (n - size, 0) if n - size >= 100 else (after, room)
    many = min(4, 1 + room // after)
    if room < 0 or between and many < 2:
        return []
    if between:
        return [(int(room * (i + 0.5) / (many - 1)), after) for i in range(many - 1)]
    return [(int(room * i / max(1, many - 1)), after) for i in range(many)]


def jobs():
    out = []
    for name, some in PAIRS.items():
        for k, big in some:
            g = games(k)
            for size in SIZES:
                out += [(name, size, at, after, k, big) for at, after in spread(len(g), size)
                        if len(before(big, g[at + size - 1].contest.at)) >= LEAST]
    return out + [(k, size, at, after, k, "") for k in SOONER for size in (400, 1000, 2500)
                  for at, after in spread(len(games(k)), size, True)]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    adapt._boxed = shown.before
    _, size, at, after, k, big = job
    part = games(k)[at:at + size + after]
    past, took, used = part[:size], (0.0, 0.0, 0.0), False
    if big:
        lender = fitted(before(big, past[-1].contest.at))
        some = fitted(past), fitted(past, lender)
        used = bool(lender.box), bool(some[1].box) and some[1].box.worth == (lender.box or some[1].box).worth
    else:
        times = [process_time()]
        bare = fit([g._replace(measures=None) for g in past])
        times.append(process_time())
        new = fitted(past)
        times.append(process_time())
        some = fit(past).settings, new
        times.append(process_time())
        took = tuple(b - a for a, b in zip(times, times[1:], strict=False))
        assert bare.settings.box is None
    lost = [np.array([surprise(g, f) for g, f in replay(part, s)[0][size:]]) for s in some]
    assert abs(plan(part).loss(some[1], size) - lost[1].sum()) < 1e-6
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, used, took


def summed(got, groups, sizes):
    by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=642) for k in groups
          if any(r[0][0] == k and r[0][1] in sizes for r in got)}
    return {k: told(*v) for k, v in by.items()} | {"mean": told(
        np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {"lent": summed(got, PAIRS, SIZES)}
    for s in SIZES:
        body[f"lent, {s} games"] = summed(got, PAIRS, (s,))
    body["shorter search"] = summed(got, SOONER, (400, 1000, 2500))
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in (*PAIRS, *SOONER)}
    body["had weights to lend, took them, windows"] = {k: [*(sum(r[3][i] for r in got if r[0][0] == k) for i in (0, 1)),
                                                           sum(r[0][0] == k for r in got)] for k in PAIRS}
    body["loss"] = {f"{k}, {s} games": [float(np.mean([r[1][w].mean() for r in got if r[0][:2] == (k, s)])) for w in (0, 1)]
                    for k in PAIRS for s in SIZES if any(r[0][:2] == (k, s) for r in got)}
    return body, {s: [round(float(np.mean([r[4][w] for r in got if r[0][1] == s and not r[0][5]])), 3) for w in range(3)] for s in (400, 1000, 2500)}


def settings():
    return dict(windows=[list(j) for j in jobs()], hold=HOLD, clear=CLEAR, lent=LENT, least=LEAST)


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, k in sorted({(j[0], j[4]) for j in rows}):
            print(name, "|", k, "windows", dict(Counter(j[1] for j in rows if (j[0], j[4]) == (name, k))))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W642")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body, took = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        shown.show(body, took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W642 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W642 count is not reproduced")
