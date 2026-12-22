"""W642: a league with few games takes what its numbers are worth from a bigger one.

    python -m research.climb.lent counts
    python -m research.climb.lent freeze
    python -m research.climb.lent score     # once
    python -m research.climb.lent verify

``statseye.adapt.fit(past, like=...)`` beside the same without ``like``. The bigger league's settings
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
from functools import lru_cache
from pathlib import Path
from time import process_time

import numpy as np

from statseye import adapt
from statseye._rerun import plan
from statseye.adapt import fit, replay, surprise

from . import shown
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen40.json", HERE / "results44.json"
SIZES, MOST = (50, 100, 200, 400, 1000), 1000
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
    _, size, at, after, k, big = job
    part = games(k)[at:at + size + after]
    past, took, used = part[:size], (0.0, 0.0, 0.0), False
    if big:
        lender = fit(before(big, past[-1].contest.at)).settings
        some = fit(past).settings, fit(past, like=lender).settings
        used = bool(lender.box), bool(some[1].box) and some[1].box.worth == (lender.box or some[1].box).worth
    else:
        now, times = adapt._boxed, [process_time()]
        bare = fit([g._replace(measures=None) for g in past])
        times.append(process_time())
        new = fit(past).settings
        times.append(process_time())
        adapt._boxed = shown.before
        some = fit(past).settings, new
        adapt._boxed = now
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
    return dict(windows=[list(j) for j in jobs()], hold=adapt.HOLD, clear=adapt.CLEAR, lent=LENT, least=LEAST)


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
