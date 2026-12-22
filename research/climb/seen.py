"""W649: a side whose people have played more before.

    python -m research.climb.seen counts
    python -m research.climb.seen freeze
    python -m research.climb.seen score     # once
    python -m research.climb.seen verify

Whoever picks a side knows its people. So how often each starter was seen before says something of how
good they are, and it takes no more than their names. ``Contest.people`` gives them, and the filter learns
from results what it is worth. Beside it stands the same with the side's own name in place of its people.
"""

import csv
import io
import json
import os
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay

from . import live
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen47.json", HERE / "results52.json"
SIZES = (100, 400, 1000, 2500)
GROUPS = {
    "NBA, 1994 to 2026": ("box nba",), "WNBA, 2003 to 2026": ("box wnba",), "men's college basketball, 2014 to 2026": ("box mbb",),
    "women's college basketball, 2017 to 2026": ("box wbb",), "baseball, 1961 to 1990": ("mlb 1961 1990",),
    "baseball, 2016 to 2025": ("mlb 2016 2025",), "ice hockey, NHL, 2011 to 2026": ("nhl",),
    "football, five first divisions": ("feet ES1", "feet IT1", "feet FR1", "feet L1", "feet NL1"),
    "football, seven more": ("feet PO1", "feet BE1", "feet RU1", "feet GR1", "feet SC1", "feet UKR1", "feet DK1"),
    "domestic cricket, women and men": tuple(f"bat domesticcricket/{k}" for k in (
        "cec_female", "rhf_female", "ssm_female", "wod_female", "wtb_female", "rlc_male", "odc_male", "pks_male", "ssh_male")) + ("bat newercricket/hnd_female",),
    "one-day cricket, lesser nations": ("bat newercricket/odms_male", "bat newercricket/odms_female")}


def _all(rows):
    """Games with both line-ups. ``rows`` are key, day, season, home, away, neutral, margin and two lists of people."""
    out = []
    for key, day, season, h, a, neutral, margin, one, two in rows:
        g = _game(str(key), _day(day), str(season), str(h), str(a), neutral, margin)
        out.append(g._replace(contest=replace(g.contest, people=(tuple(sorted(one)), tuple(sorted(two))))))
    return out


def basketball(k):
    first = {"nba": 1994, "wnba": 2003, "mbb": 2014, "wbb": 2017}[k]
    teams = defaultdict(dict)
    for game, season, day, where, team, x, y, five in duckdb.sql(f"""
            select game_id, season, cast(cast(game_date as date) as varchar), home_away, team_id, any_value(team_score), any_value(opponent_team_score),
                   list(distinct cast(athlete_id as varchar)) filter (starter and athlete_id is not null)
            from read_parquet('{ROOT}/playerbox/{k}-*.parquet', union_by_name=true) where season >= {first} group by 1, 2, 3, 4, 5""").fetchall():
        teams[game][where] = season, day, team, x, y, five or []
    return _all((g, v["home"][1], v["home"][0], v["home"][2], v["away"][2], False, int(v["home"][3]) - int(v["home"][4]), v["home"][5], v["away"][5])
                for g, v in teams.items() if len(v) == 2 and len(v["home"][5]) == len(v["away"][5]) == 5
                and v["home"][3] is not None and v["home"][4] is not None and v["home"][3] != v["home"][4])


def _retrosheet(name):
    """DuckDB reads no zip, so the file is unpacked once."""
    where = ROOT.parent / "climb" / "plain" / f"{name}.csv"
    if not where.exists():
        where.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(ROOT / f"retrosheet/{name}.zip") as z:
            (where.parent / f"{name}.part").write_bytes(z.read(f"{name}.csv"))
        (where.parent / f"{name}.part").replace(where)
    return where


def baseball(first, last):
    nine = defaultdict(dict)
    between = f"date between '{first}0101' and '{last}1231' and gametype = 'regular'"
    for game, side, who in duckdb.sql(f"""
            select gid, vishome, list(distinct id) from read_csv('{_retrosheet("batting")}', all_varchar=true)
            where stattype = 'value' and b_seq = '1' and b_lp in ('1', '2', '3', '4', '5', '6', '7', '8', '9') and {between} group by 1, 2""").fetchall():
        nine[game][side] = who
    rows = duckdb.sql(f"""select gid, date, season, hometeam, visteam, hruns, vruns from read_csv('{_retrosheet("gameinfo")}', all_varchar=true)
                          where {between} and hruns <> vruns""").fetchall()
    return _all((g, f"{d[:4]}-{d[4:6]}-{d[6:]}", s, h, a, False, int(x) - int(y), nine[g]["h"], nine[g]["v"])
                for g, d, s, h, a, x, y in rows if len(nine[g]) == 2)


def hockey():
    """Who dressed. A shootout is a level game, as nobody's goals tell of it."""
    sides = defaultdict(dict)
    for game, where, team, day, season, goals, who in duckdb.sql(f"""
            select game_id, home_away, any_value(team_abbrev), any_value(cast(game_date as varchar)), any_value(season), sum(goals),
                   list(distinct cast(player_id as varchar))
            from read_parquet('{ROOT}/skaters/skater_box_*.parquet', union_by_name=true) where season >= 20102011 group by 1, 2""").fetchall():
        sides[game][where] = team, day[:10], season, int(goals or 0), who
    return _all((g, v["home"][1], v["home"][2], v["home"][0], v["away"][0], False, v["home"][3] - v["away"][3], v["home"][4], v["away"][4])
                for g, v in sides.items() if len(v) == 2 and v["home"][1] < "2026-07" and min(len(v["home"][4]), len(v["away"][4])) >= 15)


def football(league):
    eleven = defaultdict(dict)
    for game, club, who in duckdb.sql(f"""
            select game_id, club_id, list(distinct player_id) from read_csv('{ROOT}/lineups/game_lineups.csv.gz', all_varchar=true)
            where type = 'starting_lineup' group by 1, 2""").fetchall():
        if len(who) == 11:
            eleven[game][club] = who
    rows = duckdb.sql(f"""select game_id, date, season, home_club_id, away_club_id, home_club_goals, away_club_goals
                          from read_csv('{ROOT}/transfermarkt/games.csv.gz', all_varchar=true) where competition_id = '{league}'""").fetchall()
    return _all((g, d[:10], s, h, a, False, int(x) - int(y), eleven[g][h], eleven[g][a])
                for g, d, s, h, a, x, y in rows if h in eleven[g] and a in eleven[g] and (x or "").isdigit() and (y or "").isdigit())


def cricket(path):
    rows = []
    with zipfile.ZipFile(ROOT / f"{path}_csv2.zip") as z:
        for name in sorted(z.namelist()):
            if not name.endswith("_info.csv"):
                continue
            seen, teams, days, who, known = {}, [], [], defaultdict(list), {}
            for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                if r[:2] == ["info", "team"]:
                    teams.append(r[2])
                elif r[:2] == ["info", "date"]:
                    days.append(r[2])
                elif r[:2] == ["info", "player"] and len(r) == 4:
                    who[r[2]].append(r[3])
                elif r[:3] == ["info", "registry", "people"]:
                    known[r[3]] = r[4]
                elif r[0] == "info" and len(r) == 3:
                    seen.setdefault(r[1], r[2])
            won = seen.get("winner") or seen.get("eliminator")
            level = any(x in path for x in ("pks", "ssh")) and seen.get("outcome") in ("draw", "tie")
            if len(teams) == 2 and (level or won in teams) and all(len(who[t]) >= 11 for t in teams):
                teams.sort()  # Nobody is at home, and the order says nothing.
                rows.append((name.split("_")[0], min(days).replace("/", "-"), seen["season"], *teams, True, 0 if level else 1 if won == teams[0] else -1,
                             *([known.get(p, p) for p in who[t]] for t in teams), max(days).replace("/", "-")))
    return [g._replace(ready=_day(r[-1]) + 80000) for g, r in zip(_all(r[:-1] for r in rows), rows, strict=True)]


@lru_cache(8)
def games(k):
    what, *rest = k.split()
    return _tidy({"box": basketball, "feet": football, "bat": cricket, "nhl": hockey, "mlb": baseball}[what](*rest))


def jobs():
    out, rng = [], np.random.default_rng(649)
    for name, some in GROUPS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(1000, n - size)
                if after < 60 or after < 300 and size > 100:
                    continue
                room = n - size - after
                many = min(max(1, 8 // len(some)), 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    some = sorted(games(k)[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    ways = [[g._replace(contest=replace(g.contest, people=people(g.contest))) for g in some] for people in (
        lambda c: ((), ()), lambda c: c.people, lambda c: (tuple(c.home), tuple(c.away)))]
    found = [replay(w, fit(w[:size]).settings) for w in ways]
    lost = [np.array(x) for x in zip(*(live.lost(g, a, b) for (g, a), (_, b) in zip(found[0][0][size:], found[1][0][size:], strict=True)), strict=True)]
    lost.append(np.array([live.lost(g, a, b)[1] for (g, a), (_, b) in zip(found[0][0][size:], found[2][0][size:], strict=True)]))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    model = found[1][1]
    worth = float(model._mean[model.index["factor:people seen before"]])
    return job, lost, week, worth / model.settings.kinds["team"].sd


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for what, way in (("people", 1), ("sides", 2)):
        for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {k: resampled([r[:3] for r in got if r[0][0] == k], way, 0, sizes, seed=649) for k in GROUPS
                  if any(r[0][0] == k and r[0][1] in sizes for r in got)}
            body[f"{what}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["worth"] = {k: float(np.mean([r[3] for r in got if r[0][0] == k])) for k in GROUPS}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1, 2)] for k in GROUPS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in GROUPS}
    return body


def settings():
    return dict(people=adapt.PEOPLE, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in GROUPS.items():
            for k in some:
                g, own = games(k), [j[1] for j in rows if j[4] == k]
                print(f"{name} | {k} {len(g)} games, {g[0].contest.season} to {g[-1].contest.season},",
                      f"{len({p for x in g for side in x.contest.people for p in side})} people, a side {np.mean([len(s) for x in g for s in x.contest.people]):.1f},",
                      f"home won {np.mean([x.margin > 0 for x in g]):.3f}, level {np.mean([x.margin == 0 for x in g]):.3f}", {s: own.count(s) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W649")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k)
            for a, b in v.items():
                if not isinstance(b, dict):
                    print(f"   {a:44}", b)
                elif "all sizes" in k or a == "mean":
                    print(f"   {a:44} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W649 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W649 count is not reproduced")
