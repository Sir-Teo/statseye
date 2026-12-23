"""W657: any number known before a game, given to ``fit``. See plan55.md.

    python -m research.climb.facts counts
    python -m research.climb.facts freeze
    python -m research.climb.facts score     # once
    python -m research.climb.facts verify
"""

import csv
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from math import log
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import closing, lines, relined
from .newcomers import ROOT, _day, _game, _tidy
from .newcomers import games as newcomers
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen55.json", HERE / "results61.json"
SIZES = (100, 400, 1000, 2500, 5000)
LEAGUES = ("GB1", "ES1", "IT1", "L1", "FR1", "TR1", "NL1", "PO1", "BE1", "RU1", "GR1", "SC1", "UKR1", "DK1")
TELL = {"football, fourteen leagues, what the starters are valued at": tuple("football " + k for k in LEAGUES),
        "tennis, men, 2011 to 2024, ranks": ("atp",), "tennis, women, 2007 to 2024, ranks": ("wta",),
        "tennis, men, ranks, with lines": ("atp lines",), "tennis, women, ranks, with lines": ("wta lines",),
        "NBA, 2011 to 2021, days of rest": ("nba old", "nba new")}
LITTLE = {"NFL, 2014 to 2026, days of rest": ("nfl",), "NHL, 2016 to 2022, days of rest": ("nhl",),
          "MLB, 2017 to 2021, days of rest": ("mlb",), "WNBA, five numbers drawn by lot": ("wnba",)}


def _with(g, facts):
    c = g.contest
    sides = ({next(iter(side)): 1.0} for side in (c.home, c.away))
    return g._replace(measures=None, did=None, contest=replace(c, home=next(sides), away=next(sides), people=((), ()), factors=facts))


def _rested(some):
    """Days since each side's last game, told from the fixtures alone: the log of them, and one over them."""
    last, gaps, out = {}, [], []
    some = sorted(some, key=lambda g: (g.contest.at, g.contest.event))
    for g in some:
        days = []
        for side in (g.contest.home, g.contest.away):
            name = next(iter(side))
            days.append((g.contest.at - last[name]) / 86400 if name in last else None)
            last[name] = g.contest.at
        gaps.append(days)
    most = 3 * max(1.0, float(np.median([d for pair in gaps for d in pair if d is not None])))
    for g, (a, b) in zip(some, gaps, strict=True):
        a, b = (None if d is None else min(max(d, 0.5), most) for d in (a, b))
        out.append(_with(g, {} if a is None or b is None else {"rest": log(a / b), "short": 1 / b - 1 / a}))
    return out


def _ranked(tour, since, priced):
    facts = {}
    with (ROOT / f"odds/{tour}.csv").open(encoding="utf8") as rows:
        for r in csv.DictReader(rows):
            if r["Date"][:1] not in "12":
                continue
            try:
                a, b, x, y = (float(r[k] or -1) for k in ("Rank_1", "Rank_2", "Pts_1", "Pts_2"))
            except ValueError:
                continue
            facts[f"{int(_day(r['Date']))}-{r['Player_1']}-{r['Player_2']}"] = (
                ({"rank": log(b / a)} if min(a, b) > 0 else {}) | ({"points": log(x / y)} if min(x, y) > 0 else {}))
    return [_with(g if priced else g._replace(line=None), facts.get(g.contest.event, {}))
            for g in relined.tennis(tour) if g.contest.at >= _day(since)]


def _valued(league):
    """The mean of what the eleven were last valued at before the day, where eight or more of them were."""
    rows = duckdb.sql(f"""
        with g as (select * from read_csv('{ROOT}/transfermarkt/games.csv.gz', all_varchar=true) where competition_id = '{league}'),
             l as (select game_id, club_id, player_id from read_csv('{ROOT}/lineups/game_lineups.csv.gz', all_varchar=true) where type = 'starting_lineup'),
             v as (select player_id, date::date as at, market_value_in_eur::double as worth from read_csv('{ROOT}/values/player_valuations.csv.gz', all_varchar=true)
                   where market_value_in_eur is not null),
             w as (select l.game_id, l.club_id, arg_max(v.worth, v.at) as worth from l join g using (game_id) join v on v.player_id = l.player_id and v.at < g.date::date
                   group by l.game_id, l.club_id, l.player_id),
             s as (select game_id, club_id, avg(worth) as worth from w group by all having count(*) >= 8)
        select g.game_id, g.date[:10], g.season, g.home_club_id, g.away_club_id, g.home_club_goals, g.away_club_goals, h.worth, a.worth
        from g left join s h on h.game_id = g.game_id and h.club_id = g.home_club_id left join s a on a.game_id = g.game_id and a.club_id = g.away_club_id
        where g.home_club_goals is not null and g.away_club_goals is not null and g.date >= '2013-07-01'""").fetchall()
    return [_with(_game(e, _day(d), y, h, a, False, int(float(x)) - int(float(z))), {"value": log(p / q)} if p and q else {})
            for e, d, y, h, a, x, z, p, q in rows]


@lru_cache(24)
def games(k):
    if k.startswith("football"):
        some = _valued(k[9:])
    elif k[:3] in ("atp", "wta"):
        some = _ranked(k[:3], "2011-01-01" if k[:3] == "atp" else "2007-01-01", "lines" in k)
    elif k == "nfl":
        with (ROOT.parent / "nfl.csv").open() as f:
            some = [_with(_game(r["game_id"], _day(r["gameday"]), r["season"], r["home_team"], r["away_team"], r["location"] == "Neutral",
                                int(r["home_score"]) - int(r["away_score"])), {"rest": float(r["home_rest"]) - float(r["away_rest"])})
                    for r in csv.DictReader(f) if r["home_score"] and int(r["season"]) >= 2014]
    elif k == "wnba":
        rng = random.Random(657)
        some = [_with(g, {f"lot {i}": rng.gauss(0, 1) for i in range(5)}) for g in newcomers("wnba")]
    else:
        some = {"nba old": relined.basketball, "nba new": lambda: lines.games("NBA, 2017 to 2021"),
                "nhl": lambda: [g for g in closing.games("NHL")[0] if "20162017" <= g.contest.season <= "20212022"],
                "mlb": lambda: [g for g in closing.games("MLB")[0] if "2017" <= g.contest.season <= "2021"]}[k]()
        some = _rested([g._replace(line=None) for g in some])
    return _tidy(some)


def jobs():
    out, rng = [], np.random.default_rng(657)
    for group in (TELL | LITTLE).values():
        for k in group:
            n = len(games(k))
            for size in SIZES:
                after = min(1000, n - size)
                if after >= 300:
                    room = n - size - after
                    many = min(8 if len(group) < 3 else 2, 1 + room // after)
                    out += [(k, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = games(name)[at:at + size + after]
    past = [g for g in some[:size] if g.ready <= some[size].contest.at]
    if len(past) < size / 2:
        return None
    lost, used = [], ()
    for known in ([g._replace(contest=replace(g.contest, factors={})) for g in past], past):
        s = fit(known, home=name[:3] not in ("atp", "wta")).settings
        lost.append(np.array([surprise(g, f) for g, f in replay(some, s)[0][size:]]))
        used = tuple(sorted(s.factors))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, lost, week, used


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: r[0])
    groups, body = TELL | LITTLE, {}
    of = {k: [r for r in got if r[0][0] in v] for k, v in groups.items()}
    for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in v], 1, 0, sizes, seed=657) for k, v in of.items() if any(r[0][1] in sizes for r in v)}
        body[name] = {k: told(*v) for k, v in by.items()}
        for what, some in (("mean where it should tell", TELL), ("mean where it hardly should", LITTLE)):
            if both := [by[k] for k in some if k in by]:
                body[name][what] = told(np.mean([v[0] for v in both]), np.mean([v[1] for v in both], axis=0))
    body["loss without and with"] = {k: [float(np.mean([r[1][w].mean() for r in v])) for w in (0, 1)] for k, v in of.items()}
    body["share of fits that use each"] = {k: {n: c / len(v) for n, c in sorted(Counter(n for r in v for n in r[3]).items())} for k, v in of.items()}
    body["counted"] = {k: sum(len(r[2]) for r in v) for k, v in of.items()}
    return body


def settings():
    return dict(worths=list(adapt.WORTHS), tells=adapt.TELLS, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in (k for group in (TELL | LITTLE).values() for k in group):
            some = games(k)
            print(f"{k:14}", len(some), Counter(n for g in some for n in g.contest.factors), {s: sum(j[:2] == (k, s) for j in jobs()) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        from .ground import show

        if RESULT.exists():
            raise SystemExit("already scored for W657")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W657 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W657 count is not reproduced")
