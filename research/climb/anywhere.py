"""W653: people are counted wherever they were seen, and what is besides in "elsewhere" is learned.

    python -m research.climb.anywhere counts
    python -m research.climb.anywhere freeze
    python -m research.climb.anywhere score     # once
    python -m research.climb.anywhere verify

W652 had two counts of people, and missed, as one did better where sides play in both competitions. Here one
count holds all, and the second is only what is besides that, which begins at nothing. What people did in this
competition is told apart from both, and is no longer left out with ``fit(games, about=...)``.
"""

import json
import os
import sys
import time
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay

from . import live
from .elsewhere import BEFORE, CUPS, LEAGUES, SIZES, YEAR, feet, men, one_kind, women
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen51.json", HERE / "results57.json"
CUP = {league: f"feet {cup}" for cup, league in CUPS.items()}
EUROPE = ("feet CL", "feet EL")
EARLY = ("feet CLQ", "feet ELQ", "feet ECLQ")
SHORT = tuple(f"bat {k}_male" for k in ("latercricket/mct", "latercricket/mlt", "newercricket/npl", "newercricket/ipt", "newercricket/msl",
                                        "newercricket/hnd", "domesticcricket/ctc"))
WHOLE = ("bat domesticcricket/rhf_female", "bat domesticcricket/wod_female", "bat latercricket/wsl_female")
# What is asked about, each with the others it is given beside.
GROUPS = {
    "football, qualifying for Europe, and the League Cup": {**{k: (*feet, *EUROPE, *EARLY) for k in EARLY}, "feet CGB": ("feet GB1", "feet FAC")},
    "football, eleven leagues beside their cups": {f"feet {k}": (*([CUP[k]] if k in CUP else []), *EUROPE) for k in LEAGUES if k not in ("GB1", "ES1", "PO1")},
    "women's cricket, two one-day cups and the Super League": {k: (*women, *WHOLE) for k in WHOLE},
    "men's cricket at home, one day and longer": {
        "bat domesticcricket/ssh_male": ("bat domesticcricket/odc_male", *men), "bat domesticcricket/odc_male": ("bat domesticcricket/ssh_male", *men),
        "bat latercricket/ipo_male": ("bat newercricket/ipt_male", *men), "bat latercricket/mcl_male": ("bat latercricket/mct_male", *men)},
    "men's cricket, seven more short leagues": {k: (*men, *SHORT) for k in SHORT},
    "cricket between nations, short games not official": {
        "bat newercricket/it20s_male": ("bat cricket/t20s_male",), "bat newercricket/it20s_female": ("bat cricket/t20s_female",)}}
WAYS = ("nobody elsewhere", "until W651", "one count", "one count and what is besides")


@lru_cache(1)
def leagues():
    """The league a club was in, by season."""
    return {(side, g.contest.season): k for k in LEAGUES for g in one_kind(f"feet {k}") for side in (*g.contest.home, *g.contest.away)}


@lru_cache(3)
def games(name, k):
    """What is asked about, from a year after the first of the others, and the others in order of time."""
    others = sorted((g for o in GROUPS[name][k] if o != k for g in one_kind(o)), key=lambda g: g.contest.at)
    own = [g for g in one_kind(k) if g.contest.at >= others[0].contest.at + YEAR]
    if k.startswith("feet"):
        def placed(g):
            c = g.contest
            return g._replace(contest=replace(c, **{x: {t: 1.0, "league:" + leagues().get((t, c.season), "none"): 1.0}
                                                    for x, t in (("home", next(iter(c.home))), ("away", next(iter(c.away))))}))
        return [placed(g) for g in own], [placed(g) for g in others]
    # Seasons are 2020 in one league and 2019/20 in another. Here every year begins in April.
    return tuple([g._replace(contest=replace(g.contest, season=str(time.gmtime(g.contest.at - 90 * 86400).tm_year))) for g in x] for x in (own, others))


def jobs():
    out, rng = [], np.random.default_rng(653)
    for name, some in GROUPS.items():
        for k in some:
            n = len(games(name, k)[0])
            for size in SIZES:
                after = min(1000, n - size)
                if after < 35 or after < 60 and size > 50 or after < 300 and size > 100:
                    continue
                room = n - size - after
                many = min(max(1, 8 // len(some)), 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after, k = job
    own, others = games(name, k)
    own = sorted(own[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    when = [g.contest.at for g in others]
    others = others[bisect_left(when, own[0].contest.at - BEFORE):bisect_left(when, own[-1].contest.at)]
    bare = [g._replace(contest=replace(g.contest, people=((), ()))) for g in others]
    cut, ways = own[size].contest.at, []

    def found(others):
        return fit([g for g in (*own[:size], *others) if g.ready <= cut], about=k).settings

    began = time.perf_counter()
    new = found(others)
    took = time.perf_counter() - began
    kept, adapt.ELSEWHERE = adapt.ELSEWHERE, ()
    try:
        count = found(others)
    finally:
        adapt.ELSEWHERE = kept
    for beside, s in ((bare, found(bare)), (others, replace(count, did={})), (others, count), (others, new)):
        ways.append(replay([*beside, *own], s)[0][size:])
    lost = [np.array([live.lost(g, a, b)[1] for (g, a), (_, b) in zip(ways[0], w, strict=True)]) for w in ways]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in ways[0]]
    return job, lost, week, bool(new.apart), took


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: ("football" not in j[0], j[0], j[4], -j[1]))))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for new, old in ((3, 2), (3, 1), (3, 0), (2, 1)):
        for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, old, sizes, seed=653) for k in GROUPS
                  if any(r[0][0] == k and r[0][1] in sizes for r in got)}
            body[f"{WAYS[new]}, beside {WAYS[old]}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["sides learned from"] = {k: float(np.mean([r[3] for r in got if r[0][0] == k])) for k in GROUPS}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in range(4)] for k in GROUPS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in GROUPS}
    print("seconds to fit", {k: round(float(np.median([r[4] for r in got if r[0][0] == k])), 2) for k in GROUPS})
    return body


def settings():
    return dict(elsewhere=list(adapt.ELSEWHERE), people=list(adapt.PEOPLE), before=BEFORE, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in GROUPS.items():
            for k in some:
                own, others = games(name, k)
                mine, theirs = ({p for g in x for side in g.contest.people for p in side} for x in (own, others))
                clubs, more = ({p for g in x for p in (*g.contest.home, *g.contest.away) if p.startswith("team:")} for x in (own, others))
                print(f"{name} | {k} {len(own)} games beside {len(others)}, in both people {len(mine & theirs) / max(1, len(mine)):.2f},",
                      f"sides {len(clubs & more) / max(1, len(clubs)):.2f}", {s: sum(j[1] == s and j[4] == k for j in rows) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W653")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k)
            for a, b in v.items():
                if not isinstance(b, dict):
                    print(f"   {a:56}", b)
                elif "all sizes" in k or a == "mean":
                    print(f"   {a:56} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W653 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W653 count is not reproduced")
