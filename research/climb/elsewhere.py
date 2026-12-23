"""W652: people are known from other competitions, too.

    python -m research.climb.elsewhere counts
    python -m research.climb.elsewhere freeze
    python -m research.climb.elsewhere score     # once
    python -m research.climb.elsewhere verify

A cricketer new to one league has played in three others, and a footballer comes from another country. With
``fit(games, about=...)`` how often people were seen in other competitions is a fact of its own, beside how
often they were seen in this one. It is kept where past games were told better with it. No side has to play
in both.

It missed its rule, as one count for both did better where sides play in both. What was tried is held here.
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
from statseye.adapt import replay, surprise
from statseye.skill import ELSEWHERE, Skill

from . import did, live
from .newcomers import _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen50.json", HERE / "results56.json"
SIZES = (50, 100, 400, 1000, 2500)
YEAR = 365 * 86400
KEEP = 0.0
BEFORE = 3 * YEAR
"""Games of other competitions are given from this long before a window on."""
LEAGUES = ("GB1", "ES1", "IT1", "L1", "FR1", "NL1", "PO1", "BE1", "TR1", "SC1", "GR1", "DK1", "RU1", "UKR1")
MEN = ("cricket/ipl_male", "cricket/bbl_male", "cricket/ntb_male", "cricket/t20s_male", "othercricket/bpl_male", "othercricket/cpl_male",
       "othercricket/psl_male", "morecricket/sma_male", "newercricket/ilt_male", "newercricket/lpl_male", "newercricket/mlc_male", "newercricket/sat_male")
WOMEN = ("cricket/t20s_female", "othercricket/wbb_female", "newercricket/hnd_female", "newercricket/wpl_female", "domesticcricket/cec_female",
         "domesticcricket/ssm_female", "domesticcricket/wtb_female")
CUPS = {"FAC": "GB1", "CDR": "ES1", "CIT": "IT1", "DFB": "L1", "NLP": "NL1", "SFA": "SC1", "DKP": "DK1", "RUP": "RU1", "GRP": "GR1",
        "POCP": "PO1", "UKRP": "UKR1"}
feet = tuple(f"feet {k}" for k in LEAGUES)
men, women = (tuple(f"bat {k}" for k in some) for some in (MEN, WOMEN))
# What is asked about, each with the others it is given beside.
GROUPS = {
    "football, France, Italy, Germany, the Netherlands": {f"feet {k}": feet for k in ("FR1", "IT1", "L1", "NL1")},
    "football, seven smaller leagues": {f"feet {k}": feet for k in ("BE1", "TR1", "SC1", "GR1", "DK1", "RU1", "UKR1")},
    "men's cricket, six newer leagues": {f"bat {k}": men for k in MEN if k[:4] in ("more", "newe") or "bpl" in k},
    "women's cricket, five leagues at home": {f"bat {k}": women for k in WOMEN[2:]},
    "NBA, beside the colleges": {"box nba": ("all mbb",)},
    "WNBA, beside the colleges": {"box wnba": ("all wbb",)},
    "football, two European cups": {"feet CL": (*feet, "feet EL"), "feet EL": (*feet, "feet CL")},
    "football, eleven cups at home": {f"feet {cup}": (f"feet {league}",) for cup, league in CUPS.items()},
    "one-day cricket, lesser nations": {"bat newercricket/odms_male": ("bat cricket/t20s_male",), "bat newercricket/odms_female": ("bat cricket/t20s_female",)}}
BOTH = [*GROUPS][-3:]
"""Here sides play in both, so their other games may teach of the sides as well."""


@lru_cache(40)
def one_kind(k):
    """The games of one competition, by its name. Ids of colleges and of clubs are not of one list."""
    if k.startswith("all "):
        some, done = did.basketball(k[4:])
        some = _tidy([g._replace(did=done.get(g.contest.event)) for g in some])
    else:
        some = did.games(k)
    out = []
    for g in some:
        c, sides = g.contest, []
        for side in (g.contest.home, g.contest.away):
            name = next(iter(side))
            sides.append({name.replace("team:", "team:college ") if k.startswith("all ") else name: 1.0})
        # Seasons of two kinds of cricket have names of two kinds.
        season = str(time.gmtime(c.at).tm_year) if "odms" in k or "t20s" in k else c.season
        out.append(g._replace(contest=replace(c, event=f"{k} {c.event}", where=k, season=season, home=sides[0], away=sides[1])))
    return out


@lru_cache(3)
def games(name, k):
    """What is asked about, from a year after the first of the others, and the others in order of time."""
    others = sorted((g for o in GROUPS[name][k] if o != k for g in one_kind(o)), key=lambda g: g.contest.at)
    own = [g for g in one_kind(k) if g.contest.at >= others[0].contest.at + YEAR]
    if name in BOTH and "football" in name:
        of = {(side, g.contest.season): g.contest.where[5:] for g in others if g.contest.where[5:] in LEAGUES
              for side in (*g.contest.home, *g.contest.away)}

        def placed(g):
            c = g.contest
            return g._replace(contest=replace(c, **{x: {t: 1.0, "league:" + of.get((t, c.season), "none"): 1.0}
                                                    for x, t in (("home", next(iter(c.home))), ("away", next(iter(c.away))))}))
        own, others = [placed(g) for g in own], [placed(g) for g in others]
    return own, others


def jobs():
    out, rng = [], np.random.default_rng(652)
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


class Apart(Skill):
    """People counted in this competition, and by itself in the others."""

    def _meet(self, game):
        other = game.where != self.settings.about
        for what, (one, two) in self._who(game).items():
            for name in {*one, *two} if other == (what == ELSEWHERE) else ():
                self.met[what][name] = self.met[what].get(name, 0) + 1


def told_by(kind, games, s):
    """``replay`` by a filter of this kind."""
    adapt.Skill = kind
    try:
        return replay(games, s)[0]
    finally:
        adapt.Skill = Skill


def fit(games, about):
    """What was tried: the second count is kept where past games surprise less with it."""
    kept, adapt.ELSEWHERE, adapt.Skill = adapt.ELSEWHERE, (), Apart
    can, adapt.Parts.can = adapt.Parts.can, lambda self, s: False  # The quick way knows only the filter that ships.
    try:
        found = adapt.fit(games, about=about)
    finally:
        adapt.ELSEWHERE, adapt.Skill, adapt.Parts.can = kept, Skill, can
    s = found.settings
    own = [g for g in found._played if g.contest.where == about]
    if not s.people or not any(all(g.contest.people) for g in found._played if g.contest.where != about):
        return s
    since, more = own[int(0.2 * len(own))].contest.at, replace(s, elsewhere=s.people)
    was, now = (sum(surprise(g, f) for g, f in told_by(Apart, found._played, t) if g.contest.at >= since) for t in (s, more))
    return more if was - now > KEEP else s


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after, k = job
    own, others = games(name, k)
    own = sorted(own[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    when = [g.contest.at for g in others]
    others = others[bisect_left(when, own[0].contest.at - BEFORE):bisect_left(when, own[-1].contest.at)]
    cut = own[size].contest.at
    began = time.perf_counter()
    s = fit([g for g in (*own[:size], *others) if g.ready <= cut], about=k)
    took = time.perf_counter() - began
    every = [*others, *own]
    ways = [told_by(Apart, every, w)[size:] for w in (replace(s, elsewhere=()), s, replace(s, elsewhere=s.people))]
    ways.append(replay(every, replace(s, elsewhere=(), did={}))[0][size:])  # As it was until W651.
    lost = [np.array([live.lost(g, a, b)[1] for (g, a), (_, b) in zip(ways[0], w, strict=True)]) for w in ways]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in ways[0]]
    return job, lost, week, bool(s.elsewhere), bool(s.apart), took, len(others)


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: (j[0] not in BOTH, j[0], j[4], -j[1]))))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for what, new, old in (("elsewhere", 1, 0), ("always, not only where it helped", 2, 0), ("beside the way until W651", 1, 3)):
        for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, old, sizes, seed=652) for k in GROUPS
                  if any(r[0][0] == k and r[0][1] in sizes for r in got)}
            body[f"{what}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    for i, what in ((3, "kept"), (4, "sides learned from")):
        body[what] = {k: float(np.mean([r[i] for r in got if r[0][0] == k])) for k in GROUPS}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in range(4)] for k in GROUPS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in GROUPS}
    print("seconds to fit", {k: round(float(np.median([r[5] for r in got if r[0][0] == k])), 2) for k in GROUPS})
    return body


def settings():
    return dict(keep=KEEP, people=list(adapt.PEOPLE), before=BEFORE, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in GROUPS.items():
            for k in some:
                own, others = games(name, k)
                mine = {p for g in own for side in g.contest.people for p in side}
                theirs = {p for g in others for side in g.contest.people for p in side}
                print(f"{name} | {k} {len(own)} games beside {len(others)}, people seen in both {len(mine & theirs) / max(1, len(mine)):.2f}",
                      {s: sum(j[1] == s and j[4] == k for j in rows) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W652")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k)
            for a, b in v.items():
                if not isinstance(b, dict):
                    print(f"   {a:52}", b)
                elif "all sizes" in k or a == "mean":
                    print(f"   {a:52} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W652 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W652 count is not reproduced")
