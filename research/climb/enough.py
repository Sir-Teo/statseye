"""W662: what else was counted in a game, from 500 past games on, on games never used for it. See plan60.md.

    python -m research.climb.enough counts
    python -m research.climb.enough freeze
    python -m research.climb.enough score     # once
    python -m research.climb.enough verify
"""

import csv
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt, scores
from statseye.scores import Scored

from . import asked, did, seen, shown
from .counted import _ahead
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game, _named, _num

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen60.json", HERE / "results68.json"
SIZES, AFTER, WINDOWS = (700, 1000, 2500, 5000), 600, 8
if asked() == "enough":
    scores.STEADY = None  # This count was made before what is steady in the numbers of a side was left out.
COLUMNS = ("minutes", "points", "rebounds", "assists", "steals", "blocks", "turnovers", "field_goals_attempted", "free_throws_attempted")


def _basketball(k, first, last):
    """Numbers are given only where the points of the players are those of the game, so that nobody is left out."""
    games, out = defaultdict(dict), []
    for game, season, day, where, team, mine, *numbers in duckdb.sql(f"""
            select cast(game_id as varchar), any_value(season), cast(any_value(cast(game_date as date)) as varchar), home_away, any_value(team_id), any_value(team_score),
                   {', '.join(f'sum(coalesce(try_cast({c} as double), 0))' for c in COLUMNS)}
            from read_parquet('{ROOT}/playerbox/{k}-*.parquet', union_by_name=true) where season between {first} and {last} group by game_id, home_away""").fetchall():
        games[game][where] = season, day, team, mine, numbers
    for game, v in games.items():
        if set(v) == {"home", "away"} and None not in (v["home"][3], v["away"][3]) and v["home"][3] != v["away"][3]:
            (season, day, home, h, x), (_, _, away, a, y) = v["home"], v["away"]
            whole = x[1] == h and y[1] == a
            out.append((_game(game, _day(day), season, home, away, False, int(h) - int(a)), h + a, {c: p + q for c, p, q in zip(COLUMNS, x, y, strict=True)} if whole else None))
    return out


def _bat(first, last):
    some, done = did.baseball(first, last)
    runs = {g: float(h) + float(a) for g, h, a in duckdb.sql(
        f"select gid, hruns, vruns from read_csv('{seen._retrosheet('gameinfo')}', all_varchar=true) where date between '{first}0101' and '{last}1231'").fetchall() if h and a}
    out = []
    for g in some:
        if g.contest.event in runs:
            sums = defaultdict(float)
            for numbers in done.get(g.contest.event, {}).values():
                for k, v in numbers.items():
                    sums[k] += v
            out.append((g._replace(did=done.get(g.contest.event)), runs[g.contest.event], dict(sums) or None))
    return out


def _gridiron():
    q = duckdb.sql(f"select * from read_parquet('{ROOT}/nflteam/*.parquet', union_by_name=true) where season <= 2010")
    team = {(r["game_id"], r["team"]): r for r in (dict(zip(q.columns, x, strict=True)) for x in q.fetchall())}
    out = []
    with (ROOT.parent / "nfl.csv").open(encoding="utf8") as f:
        for g in csv.DictReader(f):
            a, b = (team.get((g["game_id"], g[k])) for k in ("home_team", "away_team"))
            if g["home_score"] and int(g["season"]) <= 2010 and g["home_score"] != g["away_score"]:
                h, w = int(g["home_score"]), int(g["away_score"])
                out.append((_game(g["game_id"], _day(g["gameday"]), g["season"], g["home_team"], g["away_team"], g["location"] == "Neutral", h - w), h + w,
                            {c: _num(a[c]) + _num(b[c]) for c in shown.GRID} if a and b else None))
    return out


def _australian():
    out = []
    for path in sorted((ROOT / "afl").glob("matches_*.csv")):
        if "1960" <= path.stem[-4:] <= "1995":
            with path.open(encoding="utf8") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    a, b = ([(_num(r[f"team_{t}_{q}_goals"]), _num(r[f"team_{t}_{q}_behinds"])) for q in ("q1", "q2", "q3", "final")] for t in (1, 2))
                    both = [(x + u, y + v) for (x, y), (u, v) in zip(a, b, strict=True)]
                    first, half, third, total = (6 * x + y for x, y in both)
                    margin = 6 * (a[-1][0] - b[-1][0]) + a[-1][1] - b[-1][1]
                    if margin:
                        out.append((_game(f"{path.stem} {i}", _day(r["date"][:10]), r["year"], r["team_1_team_name"], r["team_2_team_name"], False, margin), total,
                                    dict(first=first, half=half, third=third, goals=both[-1][0], behinds=both[-1][1])))
    return out


def _volleyball(*paths):
    """How much is scored is the points that both sides won themselves."""
    rows, times, out = defaultdict(dict), Counter(), []
    for path in sorted(p for x in paths for p in ROOT.glob(x)):
        with path.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                came, text = re.fullmatch(r"[WL] (\d)-(\d)", r["Result"].strip()), r["Opponent"].strip()
                if came:
                    other, _, where = text.lstrip("@ ").partition(" @")
                    other, us = _named(re.sub(r"^#\d+ ", "", other).strip()), r["Team"].strip()
                    month, day, year = r["Date"].split("(")[0].strip().split("/")
                    key = f"{year}-{month}-{day}", min(us, other), max(us, other)
                    i = times[key, us]
                    times[key, us] += 1
                    rows[*key, i][us] = r["Season"][:4], text.startswith("@"), bool(where), int(came[1]) - int(came[2]), _num(r["PTS"]), [_num(r[c]) for c in shown.VOLLEY]
    for (date, a, b, i), v in rows.items():
        if len(v) == 2 and v[a][4] and v[b][4]:
            (season, away, where, margin, p, x), (_, other, _, _, q, y) = v[a], v[b]
            neutral = where or away == other
            h, w, sign = (b, a, -1) if away and not neutral else (a, b, 1)
            out.append((_game(f"{date} {a} {b} {i}", _day(date), season, h, w, neutral, sign * margin), p + q,
                        {c: m + n for c, m, n in zip(shown.VOLLEY, x, y, strict=True)}))
    return out


def _cricket(*paths):
    """The runs of both innings."""
    out = []
    for path in paths:
        with zipfile.ZipFile(ROOT / f"{path}_csv2.zip") as z:
            names = set(z.namelist())
            for name in sorted(names):
                balls = name.replace("_info", "")
                if not name.endswith("_info.csv") or balls not in names:
                    continue
                said, teams = {}, []
                for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                    if r[:2] == ["info", "team"]:
                        teams.append(r[2])
                    elif r[0] == "info" and len(r) == 3:
                        said.setdefault(r[1], r[2])
                won = said.get("winner") or said.get("eliminator")
                if won not in teams or len(teams) != 2:
                    continue
                teams.sort()
                runs = wickets = bowled = fours = dots = 0
                sides = set()
                for r in csv.DictReader(io.StringIO(z.read(balls).decode("utf8"))):
                    if r["innings"] in ("1", "2"):
                        bat = int(r["runs_off_bat"])
                        sides.add(r["batting_team"])
                        runs, wickets, fours, dots = runs + bat + int(r["extras"]), wickets + bool(r["player_dismissed"]), fours + (bat >= 4), dots + (bat == 0)
                        bowled += not (r["wides"] or r["noballs"])
                if len(sides) == 2:
                    out.append((_game(name.split("_")[0], _day(said["date"]), said["season"], *teams, True, 1 if won == teams[0] else -1), runs,
                                dict(wickets=wickets, balls=bowled, boundaries=fours, dots=dots)))
    return out


def _football(*lands):
    out = []
    for path in sorted((ROOT / "footballjson").glob("*.json")):
        year, land, _ = path.stem.split(".")
        if land in lands:
            for i, m in enumerate(json.loads(path.read_text())["matches"]):
                s = m.get("score") if isinstance(m.get("score"), dict) else {"ft": m.get("score")}
                if s.get("ft"):
                    (h, a), half = s["ft"], s.get("ht")
                    out.append((_game(f"{path.stem} {i:04}", _day(m["date"]), year[:4], f"{m['team1']} {land}", f"{m['team2']} {land}", False, h - a), h + a,
                                {"half": float(sum(half))} if half else None))
    return out


GROUPS = {
    "college basketball, men, 2005 to 2013": lambda: _basketball("mbb", 2005, 2013),
    "college basketball, women, 2014 to 2016": lambda: _basketball("wbb", 2014, 2016),
    "MLB, 1975 to 2009": lambda: _bat(1975, 2009), "NFL, 1999 to 2010": _gridiron, "Australian football, 1960 to 1995": _australian,
    "college volleyball, women, first level": lambda: _volleyball("volleyball/*_div1_*.csv"),
    "college volleyball, women, levels two and three": lambda: _volleyball("volleyball/*_div[23]_*.csv"),
    "college volleyball, men": lambda: _volleyball("mensvolleyball/men/*.csv"),
    "T20 cricket between nations, men": lambda: _cricket("cricket/t20s_male"), "one-day cricket between nations, men": lambda: _cricket("cricket/odis_male"),
    "football, England, four levels, half-time": lambda: _football("en"), "football, five lands, half-time": lambda: _football("de", "es", "it", "fr", "nl", "pt"),
}
NAMES = tuple(GROUPS)


@lru_cache(4)
def games(name):
    rows = GROUPS[name]()
    held = {g.contest.event: rest for g, *rest in rows}
    return [Scored(g, float(held[g.contest.event][0]), None, held[g.contest.event][1]) for g in _tidy([g for g, *_ in rows])]


def jobs():
    out, rng = [], np.random.default_rng(662)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 300:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted(games(name)[at:at + size + after], key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    ways = {"before": _ahead([g._replace(counted=None) for g in some], size)[0]}
    ways["counted"], used = _ahead(some, size)
    totals = np.array([g.total for g in past])
    bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in (0.3, 0.5, 0.7)]

    def lost(t, came):
        chance = np.clip([t.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if came > b else 1 - p) for p, b in zip(chance, bars, strict=True)]), (came - t.mean) ** 2 / totals.var()

    out = {k: np.array([lost(t, g.total) for t, g in zip(v, rest, strict=True)]) for k, v in ways.items()}
    count, total = len(past) + np.arange(len(rest)), totals.sum() + np.concatenate([[0], np.cumsum([g.total for g in rest])[:-1]])
    out["average"] = np.column_stack([np.full(len(rest), np.nan), (np.array([g.total for g in rest]) - total / count) ** 2 / totals.var()])
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week, used


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}
    for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {}
        for k in NAMES:
            if rows := [(job, [out["before"][:, 0], out["counted"][:, 0]], week) for job, out, week, _ in got if job[0] == k and job[1] in sizes]:
                by[k] = resampled(rows, 1, 0, sizes, seed=662)
        body[f"what else was counted, {sized}"] = {k: told(*v) for k, v in by.items()} | {
            "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["share of squared error taken off the average"] = share = {}
    for k in NAMES:
        for s in SIZES:
            if some := [r[1] for r in got if r[0][:2] == (k, s)]:
                flat = np.concatenate([o["average"][:, 1] for o in some]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][:, 1] for o in some]).mean() / flat) for w in ("before", "counted")}
    body["used"] = {k: {str(s): f"{sum(r[3] for r in some)} of {len(some)}" for s in SIZES if (some := [r for r in got if r[0][:2] == (k, s)])} for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(many=scores.MANY, quiet=list(scores.QUIET), hold=adapt.HOLD, clear=adapt.CLEAR, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            print(f"{k:50}{len(some):6}  {some[0].game.contest.season} to {some[-1].game.contest.season}  usual {np.mean([g.total for g in some]):6.1f}",
                  f"counted {sum(bool(g.counted) for g in some):6}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
            print("     ", {n: round(float(np.mean([g.counted[n] for g in some if g.counted])), 1) for n in next(g.counted for g in some if g.counted)})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W662")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        if kept.pop("used") != now.pop("used"):
            raise SystemExit("the numbers were not used in the same windows")
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W662 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W662 count is not reproduced")
