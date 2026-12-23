"""W658: what is with a side for some days only, and longer contests. See plan56.md.

    python -m research.climb.fades counts
    python -m research.climb.fades freeze
    python -m research.climb.fades score     # once
    python -m research.climb.fades verify

What fades did not hold, and is no longer in ``statseye``. All of this was counted, and counted again to the last
digit, at commit d748083. What is counted here now is that without either, and with longer contests.
"""

import csv
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import closing, data, lines, relined
from .newcomers import ROOT, _day, _game
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen56.json", HERE / "results62.json"
SIZES = (100, 400, 1000, 2500, 5000)
MEN, WOMEN = "tennis, men, 2011 to 2024", "tennis, women, 2007 to 2024"
TENNIS = (MEN + ", by surface", WOMEN + ", by surface", MEN, WOMEN)
TEAMS = ("NBA, 2017 to 2021", "NFL, 1999 to 2013", "NHL, to 2016", "MLB, to 2016")
LONG = (MEN + ", by surface", MEN + ", by surface, without lines")
FORMS = getattr(adapt, "FORMS", None)


def _priced(sport, until):
    """The seasons before those of W654, with what the closing price says."""
    some, price = closing.games(sport)
    return [g._replace(measures=None, did=None, contest=replace(g.contest, people=((), ())),
                       line=lines.SPREAD[sport] * data.norm.inv_cdf(price[g.contest.event]) if g.contest.event in price else None)
            for g in some if g.contest.season < until]


@lru_cache(6)
def games(name):
    if name.startswith("tennis"):
        tour, known = ("wta" if "women" in name else "atp"), {}
        with (ROOT / f"odds/{tour}.csv").open(encoding="utf8") as rows:
            for r in csv.DictReader(rows):
                if r["Date"][:1] in "12":
                    known[f"{int(_day(r['Date']))}-{r['Player_1']}-{r['Player_2']}"] = r["Surface"], tour == "atp" and r["Best of"] == "5"
        some = []
        for g in relined.tennis(tour):
            if g.contest.at >= _day("2007-01-01" if tour == "wta" else "2011-01-01"):
                ground, long = known[g.contest.event]
                some.append(g._replace(line=None if "without lines" in name else g.line,
                                       contest=replace(g.contest, on=(ground,) if "surface" in name else (), long=long)))
    elif name.startswith("NBA"):
        some = lines.games(name)
    elif name.startswith("NFL"):
        with (ROOT.parent / "nfl.csv").open() as f:
            some = [_game(r["game_id"], _day(r["gameday"]), r["season"], r["home_team"], r["away_team"], r["location"] == "Neutral",
                          int(r["home_score"]) - int(r["away_score"]))._replace(line=float(r["spread_line"]) if r["spread_line"] else None)
                    for r in csv.DictReader(f) if r["home_score"] and int(r["season"]) <= 2013]
    else:
        some = _priced(name[:3], "20162017" if name.startswith("NHL") else "2017")
    return sorted(some, key=lambda g: (g.contest.at, g.contest.event))


def jobs():
    out, rng = [], np.random.default_rng(658)
    for name in dict.fromkeys((*TENNIS, *TEAMS, *LONG)):
        n = len(games(name))
        for size in SIZES:
            after = min(1000, n - size)
            if after >= 300:
                room = n - size - after
                many = min(8, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    """Every window by ``fit`` without either, with what fades, with longer contests, and with both."""
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = games(name)[at:at + size + after]
    if sum(g.contest.at + 43200 <= some[size].contest.at for g in some[:size]) < size / 2:
        return None
    lost, used = [], []
    for forms, long in ((), False), (FORMS, False), ((), True), (FORMS, True):
        if forms and FORMS is None or forms is None:
            lost.append(lost[-1])
            used.append(used[-1])
            continue
        if long and name not in LONG:
            lost.append(lost[len(lost) - 2])
            continue
        whole = some if long else [g._replace(contest=replace(g.contest, long=False)) if g.contest.long else g for g in some]
        adapt.FORMS = forms
        s = fit([g for g in whole[:size] if g.ready <= some[size].contest.at], home=not name.startswith("tennis")).settings
        adapt.FORMS = FORMS
        lost.append(np.array([surprise(g, f) for g, f in replay(whole, s)[0][size:]]))
        used.append(("form" in s.kinds, s.long))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, lost, week, (used[1][0], used[-1][1])


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: r[0])
    body = {}
    for what, new, old, groups in (("what fades", 1, 0, (TENNIS, TEAMS)), ("longer contests", 2, 0, (LONG,)), ("both", 3, 0, (LONG[:1],))):
        for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            told_of = {}
            for title, group in zip(("mean of these", "mean of the teams"), groups, strict=False):
                by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, old, sizes, seed=658) for k in group
                      if any(r[0][0] == k and r[0][1] in sizes for r in got)}
                told_of |= {k: told(*v) for k, v in by.items()}
                if by:
                    told_of[title] = told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))
            body[f"{what}, {name}"] = told_of
    names = dict.fromkeys((*TENNIS, *TEAMS, *LONG))
    body["loss without either, with what fades, with longer, with both"] = {
        k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in range(4)] for k in names}
    body["share of fits where something fades"] = {
        k: {str(s): float(np.mean([r[3][0] for r in got if r[0][:2] == (k, s)])) for s in SIZES if any(r[0][:2] == (k, s) for r in got)} for k in names}
    body["how much a longer contest widens the gap"] = {k: float(np.mean([r[3][1] for r in got if r[0][0] == k])) for k in LONG}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def settings():
    return dict(forms=[0.3, 0.5, 0.7], fade=10.0, slower=0.3, lengths=list(adapt.LENGTHS), longer=adapt.LONGER, spread=adapt.SPREAD,
                windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in dict.fromkeys((*TENNIS, *TEAMS, *LONG)):
            some = games(k)
            print(f"{k:52}", len(some), "with a line", sum(g.line is not None for g in some), "long", sum(g.contest.long for g in some),
                  some[0].contest.season, some[-1].contest.season, Counter(j[1] for j in jobs() if j[0] == k))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        from .ground import show

        if RESULT.exists():
            raise SystemExit("already scored for W658")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        if FORMS is None:
            kept, now = ({k: v for k, v in body.items() if k.startswith("longer")} | {
                "loss": {k: [v[0], v[2]] for k, v in body["loss without either, with what fades, with longer, with both"].items()}} for body in (kept, now))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W658 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W658 count is not reproduced")
