"""W640 and W641: what else a game shows of its sides, beside the margin.

    python -m research.climb.shown design    # the sports it was found on
    python -m research.climb.shown counts
    python -m research.climb.shown freeze
    python -m research.climb.shown score     # once
    python -m research.climb.shown verify

W640 helped on average and harmed the WNBA, so it did not ship. W641 holds the numbers back more
firmly, on sports not used for either. Say ``W641`` after the word for that round.

``statseye.adapt.fit`` with a game's other numbers in ``Played.measures``, beside the same without.
Every number a file has is given, and nobody says which of them matter.
"""

import csv
import gzip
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
from time import process_time

import duckdb
import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import carries, kin
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told
from .strangers import _named

HERE = Path(__file__).parent
SIZES, MOST = (100, 200, 400, 1000, 2500), 1000
DESIGN = {
    "football, Belgium, Turkey and Greece": ("B1", "T1", "G1"), "county T20 cricket": ("cricket/ntb_male",),
    "men's T20 cricket between nations": ("cricket/t20s_male",), "NFL": ("nfl",),
    "college volleyball, first level": ("div1",), "college baseball": ("baseball",),
}
SPORTS = {
    "T20 cricket leagues": ("cricket/ipl_male", "cricket/bbl_male", "othercricket/psl_male", "othercricket/cpl_male", "othercricket/bpl_male"),
    "women's T20 cricket": ("cricket/t20s_female", "othercricket/wbb_female"),
    "one-day cricket": ("cricket/odis_male", "othercricket/odis_female", "domesticcricket/rlc_male"),
    "college volleyball, levels two and three": ("div2", "div3"),
    "men's college basketball": ("mbb",), "women's college basketball": ("wbb",), "WNBA": ("wnba",),
    "NHL": ("nhl",), "football, Holland, Portugal and Scotland": ("N1", "P1", "SC0"),
    "handball, German league, with half-time": ("hbl",),
}
AGAIN = {
    "NBA": ("nba",), "college football": ("cfb",), "MLB": ("mlb",), "men's tennis": ("atp",), "women's tennis": ("wta",),
    "Australian football": ("afl",),
    "T20 cricket within India": ("morecricket/sma_male",),
}
ROUNDS = {"W640": (SPORTS, HERE / "frozen38.json", HERE / "results42.json", 30.0, 2.0),
          "W641": (AGAIN, HERE / "frozen39.json", HERE / "results43.json", 300.0, 3.0)}
"""The sports, the files, and how firmly and how clearly (``adapt.HOLD`` and ``adapt.CLEAR``)."""
VOLLEY = ("Kills", "Errors", "Total Attacks", "Assists", "Aces", "SErr", "Digs", "RErr", "Block Solos", "Block Assists", "BErr")
HOOPS = ("assists", "blocks", "defensive_rebounds", "field_goals_made", "field_goals_attempted", "fouls", "free_throws_made",
         "free_throws_attempted", "offensive_rebounds", "steals", "three_point_field_goals_made",
         "three_point_field_goals_attempted", "turnovers")
FEET = dict(shots=("HS", "AS"), target=("HST", "AST"), corners=("HC", "AC"), fouls=("HF", "AF"), yellow=("HY", "AY"),
            red=("HR", "AR"), half=("HTHG", "HTAG"))
GRID = ("completions", "attempts", "passing_yards", "passing_interceptions", "sacks_suffered", "passing_first_downs", "passing_epa",
        "carries", "rushing_yards", "rushing_first_downs", "rushing_epa", "rushing_fumbles_lost", "penalties", "penalty_yards",
        "punt_returns", "fg_made", "pt_att")


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _with(g, numbers):
    return g._replace(measures=numbers)


def volleyball(level, folder="volleyball"):
    rows, seen, out = defaultdict(dict), Counter(), []
    for path in sorted((ROOT / folder).glob(f"*_{level}_*.csv")):
        with path.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                came = re.fullmatch(r"[WL] (\d)-(\d)", r["Result"].strip())
                if not came:
                    continue
                text = r["Opponent"].strip()
                other, _, where = text.lstrip("@ ").partition(" @")
                other, us = _named(re.sub(r"^#\d+ ", "", other).strip()), r["Team"].strip()
                month, day, year = r["Date"].split("(")[0].strip().split("/")
                date = f"{year}-{month}-{day}"
                i = seen[date, us, other]
                seen[date, us, other] += 1
                rows[date, min(us, other), max(us, other), i][us] = (
                    r["Season"][:4], text.startswith("@"), bool(where), int(came[1]) - int(came[2]), [_num(r[c]) for c in VOLLEY])
    for (date, a, b, i), v in rows.items():
        if len(v) == 2:  # Both sides told of it, and each only of itself.
            (season, away, where, margin, x), (_, other, _, _, y) = v[a], v[b]
            neutral = where or away == other
            h, w, sign = (b, a, -1) if away and not neutral else (a, b, 1)
            out.append(_with(_game(f"{date} {a} {b} {i}", _day(date), season, h, w, neutral, sign * margin),
                             {c: sign * (p - q) for c, p, q in zip(VOLLEY, x, y, strict=True)}))
    return out


def cricket(path):
    out = []
    with zipfile.ZipFile(ROOT / f"{path}_csv2.zip") as z:
        names = set(z.namelist())
        for name in sorted(names):
            balls = name.replace("_info", "")
            if not name.endswith("_info.csv") or balls not in names:
                continue
            seen, teams = {}, []
            for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                if r[:2] == ["info", "team"]:
                    teams.append(r[2])
                elif r[0] == "info" and len(r) == 3:
                    seen.setdefault(r[1], r[2])
            won = seen.get("winner") or seen.get("eliminator")
            if won not in teams or len(teams) != 2:
                continue
            teams.sort()  # Nobody is at home, and the order says nothing.
            did = {t: [0] * 5 for t in teams}
            for r in csv.DictReader(io.StringIO(z.read(balls).decode("utf8"))):
                if r["innings"] in ("1", "2") and r["batting_team"] in did:
                    t, runs = did[r["batting_team"]], int(r["runs_off_bat"])
                    t[0] += runs + int(r["extras"])
                    t[1] += bool(r["player_dismissed"])
                    t[2] += not (r["wides"] or r["noballs"])
                    t[3] += runs >= 4
                    t[4] += runs == 0
            a, b = (did[t] for t in teams)
            numbers = None
            if a[2] and b[2]:
                numbers = dict(runs=a[0] - b[0], wickets=b[1] - a[1], balls=a[2] - b[2], rate=6 * (a[0] / a[2] - b[0] / b[2]),
                               boundaries=a[3] - b[3], dots=a[4] / a[2] - b[4] / b[2])
            out.append(_with(_game(name.split("_")[0], _day(seen["date"]), seen["season"], *teams, True,
                                   1 if won == teams[0] else -1), numbers))
    return out


def football(league):
    out = []
    for path in sorted((ROOT / "leagues").glob(f"{league}-*.csv")):
        with path.open(encoding="latin-1") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if not r.get("FTHG") or not r.get("FTAG") or not r.get("Date"):
                    continue
                d, m, y = r["Date"].split("/")
                y = "20" + y if len(y) == 2 else y
                numbers = {k: _num(r.get(h)) - _num(r.get(a)) for k, (h, a) in FEET.items()} if r.get("HS") else None
                out.append(_with(_game(f"{path.stem} {i}", _day(f"{y}-{m}-{d}"), int(y) - (int(m) < 7), r["HomeTeam"], r["AwayTeam"],
                                       False, int(r["FTHG"]) - int(r["FTAG"])), numbers))
    return out


def hoops(league):
    ask = ", ".join(f"h.{c} - a.{c}" for c in HOOPS)
    box = f"read_parquet('{ROOT}/teambox/{league}-*.parquet', union_by_name=true)"
    rows = duckdb.sql(f"""
        select distinct on (h.game_id) h.game_id, cast(h.game_date as varchar), h.season, h.team_id, a.team_id,
               h.team_score, a.team_score, h.field_goals_attempted > 0 and a.field_goals_attempted > 0, {ask}
        from {box} h join {box} a on h.game_id = a.game_id and h.team_home_away = 'home' and a.team_home_away = 'away'
        where h.team_score + a.team_score > 0 and h.team_score <> a.team_score and h.team_id > 0 and a.team_id > 0
          and h.season_type in (2, 3) order by h.game_id""").fetchall()
    return [_with(_game(r[0], _day(r[1]), r[2], r[3], r[4], False, r[5] - r[6]),
                  dict(zip(HOOPS, map(_num, r[8:]), strict=True)) if r[7] and None not in r[8:] else None) for r in rows]


def hockey():
    names = ("shots_on_goal", "hits", "blocked_shots", "giveaways", "takeaways", "pim", "power_play_goals")
    ask = ", ".join(f"sum(case when home_away = 'home' then {c} else -{c} end)" for c in names)
    did = {str(r[0]): dict(zip(names, map(_num, r[1:]), strict=True)) for r in duckdb.sql(
        f"select game_id, {ask} from read_parquet('{ROOT}/skaters/skater_box_*.parquet', union_by_name=true) group by 1").fetchall()}
    return [_with(g, did.get(g.contest.event)) for g in kin.games("nhl") if int(g.contest.season) >= 2011]


def handball():
    half = {}
    for path in sorted((ROOT / "openligadb").glob("*.json")):
        if path.stem.startswith(carries.HALL["handball"]):
            for m in json.loads(path.read_text()):
                sides = [((m.get(t) or {}).get("teamName") or "").strip() for t in ("team1", "team2")]
                for r in m.get("matchResults") or ():
                    if "albzeit" in r["resultName"] and r["pointsTeam1"] is not None and m.get("matchDateTime"):
                        key = " ".join(("handball", m["matchDateTime"][:10], *(carries.ALIKE.get(x, x) for x in sides)))
                        half.setdefault(key, {"half": float(r["pointsTeam1"] - r["pointsTeam2"])})
    return [_with(g, half.get(g.contest.event)) for g in carries.games("handball")]


def grid():
    q = duckdb.sql(f"select * from read_parquet('{ROOT}/nflteam/*.parquet', union_by_name=true)")
    did = {(r["game_id"], r["team"]): r for r in (dict(zip(q.columns, x, strict=True)) for x in q.fetchall())}
    out = []
    with open(ROOT.parent / "nfl.csv", encoding="utf8") as f:
        for g in csv.DictReader(f):
            a, b = (did.get((g["game_id"], g[k])) for k in ("home_team", "away_team"))
            if a and b and g.get("home_score"):
                out.append(_with(_game(g["game_id"], _day(g["gameday"]), g["season"], g["home_team"], g["away_team"],
                                       g.get("location") == "Neutral", int(float(g["home_score"])) - int(float(g["away_score"]))),
                                 {c: _num(a[c]) - _num(b[c]) for c in GRID}))
    return out


def baseball():
    out = []
    for path in sorted((ROOT / "collegebaseball").glob("*.csv.gz")):
        held = {}
        with gzip.open(path, "rt", encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                if r["runs_total"].isdigit():
                    held.setdefault(r["contest_id"], {})[r["home_away"]] = r
        for k, x in held.items():
            if set(x) == {"home", "away"} and x["home"]["runs_total"] != x["away"]["runs_total"]:
                a, b = x["home"], x["away"]
                d = a["game_date"][:10].split("/")
                if len(d) == 3:
                    out.append(_with(_game(k, _day(f"{d[2]}-{d[0]}-{d[1]}"), a["season"], a["team"], b["team"], False,
                                           int(a["runs_total"]) - int(b["runs_total"])), {c: _num(a[c]) - _num(b[c]) for c in ("hits", "errors")}))
    return out


def gridiron():
    """College football. The box is ESPN's, and the scores are from a list of games."""
    plain = ("firstDowns", "totalYards", "netPassingYards", "rushingYards", "rushingAttempts", "turnovers", "fumblesLost", "interceptions")
    ask = ", ".join(f'"{c}"' for c in plain)
    did = defaultdict(dict)
    for r in duckdb.sql(f"""select game_id, home_away, "possessionTime", "totalPenaltiesYards", "completionAttempts", {ask}
                            from read_parquet('{ROOT}/teambox/cfb-*.parquet', union_by_name=true)""").fetchall():
        clock, flags, passes = ((x or "").replace("-", "/").replace(":", "/").split("/") for x in r[2:5])
        did[str(r[0])][r[1]] = [*map(_num, r[5:]), _num(clock[0]), _num(flags[-1]), _num(passes[0]), _num(passes[-1])]
    names, out = (*plain, "minutes", "penalty yards", "completions", "attempts"), []
    with (ROOT / "collegefootball/cfb_games_info.csv").open(encoding="latin-1") as f:
        for g in csv.DictReader(f):
            both = did.get(g["game_id"], {})
            if not g["home_points"].isdigit() or not g["away_points"].isdigit() or g["home_points"] == g["away_points"]:
                continue
            numbers = {c: a - b for c, a, b in zip(names, both["home"], both["away"], strict=True)} if len(both) == 2 else None
            out.append(_with(_game(g["game_id"], _day(g["start_date"][:10]), g["season"], g["home_id"], g["away_id"],
                                   g["neutral_site"] == "TRUE", int(g["home_points"]) - int(g["away_points"])), numbers))
    return out


def major(first="2005", last="2026"):
    names, did, out = ("h", "d", "t", "hr", "w", "k", "sb", "gdp"), {}, []
    with zipfile.ZipFile(ROOT / "retrosheet/batting.zip") as z, z.open(z.namelist()[0]) as f:
        for r in csv.DictReader(io.TextIOWrapper(f, "utf8")):
            if first <= r["gid"][3:7] <= last and r["stattype"] == "value":
                x = did.setdefault((r["gid"], r["team"]), [0.0] * len(names))
                for i, c in enumerate(names):
                    x[i] += _num(r["b_" + c])
    with zipfile.ZipFile(ROOT / "retrosheet/gameinfo.zip") as z, z.open(z.namelist()[0]) as f:
        for g in csv.DictReader(io.TextIOWrapper(f, "utf8")):
            a, b = (did.get((g["gid"], g[k])) for k in ("hometeam", "visteam"))
            if first <= g["gid"][3:7] <= last and g["gametype"] not in ("exhibition", "allstar") and a and b and g["hruns"] != g["vruns"]:
                d = g["date"]
                out.append(_with(_game(g["gid"], _day(f"{d[:4]}-{d[4:6]}-{d[6:]}") + 3600 * _num(g["number"]), d[:4], g["hometeam"],
                                       g["visteam"], False, int(g["hruns"]) - int(g["vruns"])),
                                 {c: x - y for c, x, y in zip(names, a, b, strict=True)}))
    return out


def tennis(tour, folders=("older", "tennis")):
    """Nobody is at home. The files give a tournament's first day, and its rounds are put a day apart."""
    names = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "bpSaved", "bpFaced")
    day, out = {"R128": 0, "R64": 1, "R32": 2, "RR": 2, "R16": 3, "QF": 4, "SF": 5, "BR": 6, "F": 6}, []
    for path in sorted(p for f in folders for p in (ROOT / f).glob(f"{tour}_matches_[12]*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                sets = re.findall(r"(\d+)-(\d+)", r["score"])
                if r["round"] not in day or not sets or re.search("[A-Za-z]", r["score"]):
                    continue  # Given up, or not begun.
                d, sign = r["tourney_date"], 1 if r["winner_id"] < r["loser_id"] else -1
                sides = sorted((r["winner_id"], r["loser_id"]))
                games_ = max(1, sum(int(a) - int(b) for a, b in sets))
                numbers = {c: sign * (_num(r["w_" + c]) - _num(r["l_" + c])) for c in names} if r["w_svpt"] and r["l_svpt"] else None
                out.append(_with(_game(f"{r['tourney_id']} {r['match_num']}", _day(f"{d[:4]}-{d[4:6]}-{d[6:]}") + 86400 * day[r["round"]],
                                       d[:4], *sides, True, sign * games_), numbers))
    return out


def australian(first="1990", last="2026"):
    out = []
    for path in sorted((ROOT / "afl").glob("matches_*.csv")):
        if not first <= path.stem[-4:] <= last:
            continue
        with path.open(encoding="utf8") as f:
            for i, r in enumerate(csv.DictReader(f)):
                a, b = ([(_num(r[f"team_{t}_{q}_goals"]), _num(r[f"team_{t}_{q}_behinds"])) for q in ("q1", "q2", "q3", "final")] for t in (1, 2))
                gaps = [6 * (x - u) + y - v for (x, y), (u, v) in zip(a, b, strict=True)]
                out.append(_with(_game(f"{path.stem} {i}", _day(r["date"][:10]), r["year"], r["team_1_team_name"], r["team_2_team_name"], False, gaps[-1]),
                                 dict(first=gaps[0], half=gaps[1], third=gaps[2], goals=a[-1][0] - b[-1][0], behinds=a[-1][1] - b[-1][1])))
    return out


@lru_cache(3)
def games(k):
    own = {"cfb": gridiron, "mlb": major, "afl": australian, "atp": lambda: tennis("atp"), "wta": lambda: tennis("wta"),
           "nhl": hockey, "hbl": handball, "nfl": grid, "baseball": baseball}
    if k in own:
        out = own[k]()
    elif "/" in k:
        out = cricket(k)
    elif k.startswith("div"):
        out = volleyball(k)
    elif k in ("mbb", "wbb", "wnba", "nba"):
        out = hoops(k)
    else:
        out = football(k)
    # The order of a season's names may be set right anew, and that leaves the numbers out.
    held = {g.contest.event: g.measures for g in out}
    return [g._replace(measures=held[g.contest.event]) for g in _tidy(out)]


def jobs(sports=SPORTS):
    out = []
    for sport, some in sports.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(MOST, max(300, size))
                room = n - size - after
                if room >= 0:
                    many = min(4, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    part = games(k)[at:at + size + after]
    began = process_time()
    bare = fit([g._replace(measures=None) for g in part[:size]]).settings
    between = process_time()
    full = fit(part[:size]).settings
    took = between - began, process_time() - between
    lost = [np.array([surprise(g, f) for g, f in replay(part, s)[0][size:]]) for s in (bare, full)]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, full.box is not None, took


HELD = [300.0, 3.0]
"""How firmly and how clearly, for ``before``. As W641 had them, if nothing else is said."""


def before(s, games, lost, rounds):
    """``adapt._boxed`` as it was up to W642, which knew a game by those before it alone.

    The settings with what the other numbers of a game are worth, if there are any that help.

    How strong each side was is known before a game, as far as it is, from the games before. The
    weights are those by which a game's numbers tell that best: a side's strength is in them all,
    and the luck of the day is not in what was known before. One regression finds them.
    """
    skip = int(0.2 * len(games))
    names = sorted({n for g in games for n in g.measures or ()})
    table = np.array([[(g.measures or {}).get(n, np.nan) for n in names] for g in games], float).reshape(len(games), -1)
    table[~np.isfinite(table)] = np.nan
    usual = []
    for x in table.T:
        size = np.abs(x[np.isfinite(x) & (x != 0)])
        often = np.isfinite(x).mean() >= 0.5 and len(size) > 0
        size = size[size <= adapt.FREAK * np.median(size)] if often else size
        usual.append(adapt.sqrt(float(size @ size) / np.isfinite(x).sum()) if often else 0.0)
    names, table = [n for n, u in zip(names, usual, strict=True) if u], table[:, [u > 0 for u in usual]]
    usual = np.array([u for u in usual if u])
    if not names:
        return None
    gaps: list[float] = []
    before = lost(s, games, gaps)
    before, tries = lost(s), 2
    full = np.isfinite(table).all(1)
    full[:skip] = False
    known, margin = np.array(gaps)[full], np.array([g.margin for g in games], float)[full]
    also = adapt.BEND * np.tanh(table[full] / usual / adapt.BEND)
    if len(known) < adapt.LEAST / 2:
        return None
    free = adapt._free(s)
    ways = [{n: x for n, x in zip(adapt.NAMES, way, strict=True) if n in free} for way in adapt.WAYS]

    def count(at):
        nonlocal tries
        tries += 1
        x = s
        for name, (read, put) in free.items():
            if by := sum(v * way[name] for v, way in zip(at, ways, strict=False) if name in way):
                x = put(x, read(s) * adapt.exp(by))
        seen = np.column_stack([x.cap * np.tanh(margin / x.scale / x.cap), also])
        # The margin's own worth is free. That of the others is held back, less with more games.
        hold = np.diag([1e-6 * len(known)] + [HELD[0] * len(names) * adapt.exp(1.5 * at[-1])] * len(names))
        w = np.linalg.solve(seen.T @ seen + hold, seen.T @ known)
        along = float(known @ seen @ w)
        if along <= 0:
            raise ValueError("these numbers say nothing of strength")
        w *= float(known @ seen[:, 0]) / along  # On the same footing as the margin.
        x = adapt.replace(x, box=adapt.Box(float(w[0]), {n: (float(v), float(u)) for n, v, u in zip(names, w[1:], usual, strict=True)}, s.noise))
        loss = lost(x)
        return loss + adapt.CARE * sum(v * v for v in at[:-1]) / 2 + at[-1] ** 2 / 2, loss, x

    try:
        _, after, found = adapt._search(count, [0.7] * len(ways) + [1.0], 0.1, rounds)[1]
    except ValueError:
        return None
    return (found, after, tries) if before - after > HELD[1] else (s, before, tries)


def _held(hold, clear):
    HELD[:], adapt._boxed = (hold, clear), before


def measure(sports, hold, clear):
    with ProcessPoolExecutor(17, initializer=_held, initargs=(hold, clear)) as ran:
        got = list(ran.map(one, sorted(jobs(sports), key=lambda j: -j[1])))
    got.sort(key=lambda r: ([*sports].index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=640) for k in sports
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["used"] = {k: [sum(r[3] for r in got if r[0][0] == k), sum(r[0][0] == k for r in got)] for k in sports}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in sports}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1)] for k in sports}
    return body, {s: [float(np.mean([r[4][w] for r in got if r[0][1] == s])) for w in (0, 1)] for s in SIZES}


def settings(sports, hold, clear):
    return dict(hold=hold, clear=clear, windows=[list(j) for j in jobs(sports)])


def show(body, took):
    for name, r in body.items():
        print(name)
        for k, v in r.items():
            print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]]) if isinstance(v, dict) else v)
    print("seconds to find the settings, without and with", took)


if __name__ == "__main__":
    word, name = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "W640"
    SPORT, FROZEN, RESULT, *how = ROUNDS[name]
    if word == "design":
        show(*measure({**DESIGN, **SPORTS} if name == "W641" else DESIGN, *how))
    elif word == "counts":
        for sport, some in SPORT.items():
            print(sport)
            for k in some:
                g = games(k)
                print("  ", k, len(g), "with numbers", round(np.mean([bool(x.measures) for x in g]), 3), "sides",
                      len({t for x in g for t in (*x.contest.home, *x.contest.away)}),
                      dict(Counter(j[1] for j in jobs({sport: (k,)}))), next(x for x in g if x.measures))
    elif word == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings(SPORT, *how)) + "\n")
    elif word == "score":
        if RESULT.exists():
            raise SystemExit(f"already scored for {name}")
        assert json.loads(FROZEN.read_text()) == settings(SPORT, *how)
        body, took = measure(SPORT, *how)
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body, took)
    elif word == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(SPORT, *how)[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print(f"largest difference from the {name} count", worst)
        if worst > 1e-9:
            raise SystemExit(f"the {name} count is not reproduced")
