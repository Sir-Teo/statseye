"""W661: what else was counted in a game, both sides together, for how much is scored. See plan59.md.

    python -m research.climb.counted counts
    python -m research.climb.counted freeze
    python -m research.climb.counted score     # once
    python -m research.climb.counted verify
"""

import csv
import gzip
import json
import os
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt, scores
from statseye.scores import Scored, Total

from . import asked, carries, shown, starts
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game, _num

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen59.json", HERE / "results67.json"
SIZES, AFTER, WINDOWS = starts.SIZES, starts.AFTER, starts.WINDOWS
LATER = {k: k for k in starts.PEOPLE if k.startswith(("NBA", "WNBA", "college", "MLB", "NHL"))}
"""Later seasons of the histories that it was designed on. The numbers are those of each person, added up."""
FRESH = ("college football", "NFL, 2011 to 2024", "Australian football, 1996 to 2025", "college baseball", "handball, Germany, half-time")
LOTS = "WNBA, eight numbers drawn by lot"
NAMES = (*LATER, *FRESH, LOTS)
NBA, MLB, NFL = starts.NBA, starts.MLB, FRESH[1]
MARKET = (NBA, MLB, NFL)
if asked() == "counted":
    scores.MANY = 0  # This count was made before it was seen how many games it takes.
    scores.STEADY = None


def _college():
    plain = ("firstDowns", "totalYards", "netPassingYards", "rushingYards", "rushingAttempts", "turnovers", "fumblesLost", "interceptions")
    did, out = defaultdict(dict), []
    for r in duckdb.sql(f"""select game_id, home_away, "possessionTime", "totalPenaltiesYards", "completionAttempts", {", ".join(f'"{c}"' for c in plain)}
                            from read_parquet('{ROOT}/teambox/cfb-*.parquet', union_by_name=true)""").fetchall():
        flags, passes = ((x or "").replace("-", "/").split("/") for x in r[3:5])
        did[str(r[0])][r[1]] = [*map(_num, r[5:]), _num(flags[-1]), _num(passes[0]), _num(passes[-1])]
    names = (*plain, "penalty yards", "completions", "attempts")
    with (ROOT / "collegefootball/cfb_games_info.csv").open(encoding="latin-1") as f:
        for g in csv.DictReader(f):
            if g["home_points"].isdigit() and g["away_points"].isdigit() and g["home_points"] != g["away_points"]:
                h, a, two = int(g["home_points"]), int(g["away_points"]), did.get(g["game_id"], {})
                out.append((_game(g["game_id"], _day(g["start_date"][:10]), g["season"], g["home_id"], g["away_id"], g["neutral_site"] == "TRUE", h - a), h + a, None,
                            {c: x + y for c, x, y in zip(names, two["home"], two["away"], strict=True)} if len(two) == 2 else None))
    return out


def _gridiron():
    q = duckdb.sql(f"select * from read_parquet('{ROOT}/nflteam/*.parquet', union_by_name=true)")
    did = {(r["game_id"], r["team"]): r for r in (dict(zip(q.columns, x, strict=True)) for x in q.fetchall())}
    out = []
    with (ROOT.parent / "nfl.csv").open(encoding="utf8") as f:
        for g in csv.DictReader(f):
            a, b = (did.get((g["game_id"], g[k])) for k in ("home_team", "away_team"))
            if g["home_score"] and 2011 <= int(g["season"]) <= 2024 and g["home_score"] != g["away_score"]:
                h, w = int(g["home_score"]), int(g["away_score"])
                out.append((_game(g["game_id"], _day(g["gameday"]), g["season"], g["home_team"], g["away_team"], g["location"] == "Neutral", h - w), h + w,
                            float(g["total_line"]) if g["total_line"] else None, {c: _num(a[c]) + _num(b[c]) for c in shown.GRID} if a and b else None))
    return out


def _australian():
    out = []
    for path in sorted((ROOT / "afl").glob("matches_*.csv")):
        if "1996" <= path.stem[-4:] <= "2025":
            with path.open(encoding="utf8") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    a, b = ([(_num(r[f"team_{t}_{q}_goals"]), _num(r[f"team_{t}_{q}_behinds"])) for q in ("q1", "q2", "q3", "final")] for t in (1, 2))
                    both = [(x + u, y + v) for (x, y), (u, v) in zip(a, b, strict=True)]
                    first, half, third, total = (6 * x + y for x, y in both)
                    margin = 6 * (a[-1][0] - b[-1][0]) + a[-1][1] - b[-1][1]
                    if margin:
                        out.append((_game(f"{path.stem} {i}", _day(r["date"][:10]), r["year"], r["team_1_team_name"], r["team_2_team_name"], False, margin), total, None,
                                    dict(first=first, half=half, third=third, goals=both[-1][0], behinds=both[-1][1])))
    return out


def _baseball():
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
                d, h, w = a["game_date"][:10].split("/"), int(a["runs_total"]), int(b["runs_total"])
                if len(d) == 3:
                    out.append((_game(k, _day(f"{d[2]}-{d[0]}-{d[1]}"), a["season"], a["team"], b["team"], False, h - w), h + w, None,
                                {c: _num(a[c]) + _num(b[c]) for c in ("hits", "errors")}))
    return out


def _handball():
    held = {}
    for path in sorted((ROOT / "openligadb").glob("*.json")):
        if path.stem.startswith(carries.HALL["handball"]):
            for m in json.loads(path.read_text()):
                sides = [((m.get(t) or {}).get("teamName") or "").strip() for t in ("team1", "team2")]
                key = " ".join(("handball", (m.get("matchDateTime") or "")[:10], *(carries.ALIKE.get(x, x) for x in sides)))
                for r in m.get("matchResults") or ():
                    if r["pointsTeam1"] is not None and r["pointsTeam2"] is not None:
                        held.setdefault(key, {})["half" if "albzeit" in r["resultName"] else "end"] = float(r["pointsTeam1"]), float(r["pointsTeam2"])
    out = []
    for g in carries.games("handball"):
        x = held.get(g.contest.event, {})
        if "end" in x and abs(x["end"][0] - x["end"][1]) == abs(g.margin):
            out.append((g, sum(x["end"]), None, {"half": sum(x["half"])} if "half" in x else None))
    return out


@lru_cache(4)
def games(name):
    if name == LOTS:
        rng = random.Random(661)
        return [g._replace(counted={f"lot {i}": rng.gauss(0, 1) for i in range(8)}) for g in games(next(k for k in LATER if k.startswith("WNBA")))]
    if name in LATER:
        out = []
        for g in starts.games(name):
            sums = defaultdict(float)
            for numbers in (g.game.did or {}).values():
                for k, v in numbers.items():
                    sums[k] += v
            out.append(Scored(g.game, g.total, g.line, dict(sums) or None))
        return out
    rows = dict(zip(FRESH, (_college, _gridiron, _australian, _baseball, _handball), strict=True))[name]()
    held = {g.contest.event: rest for g, *rest in rows}
    return [Scored(g, float(held[g.contest.event][0]), *held[g.contest.event][1:]) for g in _tidy([g for g, *_ in rows])]


def jobs():
    out, rng = [], np.random.default_rng(661)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 300:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def _ahead(some, size):
    """Every game after the first ``size``, forecast from all that was out by then."""
    start = some[size].game.contest.at
    found = scores.fit([g for g in some[:size] if g.game.ready <= start])
    model, i, out = found.model(), 0, []
    done = sorted((g for g in some if g.game.ready > start), key=lambda g: (g.game.ready, g.game.contest.event))
    for g in some[size:]:
        while i < len(done) and done[i].game.ready <= g.game.contest.at:
            model.learn(done[i])
            i += 1
        out.append(model.forecast(g.game.contest).total)
    return out, bool(found.sport.settings.box)


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted(games(name)[at:at + size + after], key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    bare, none = [g._replace(line=None) for g in some], [g._replace(counted=None) for g in some]
    ways, used = {"before": _ahead([g._replace(line=None) for g in none], size)[0]}, {}
    ways["counted"], used["alone"] = _ahead(bare, size)
    if name in MARKET:
        ways["lined"], _ = _ahead(none, size)
        ways["both"], used["with past closing totals"] = _ahead(some, size)
    totals = np.array([g.total for g in past])
    if name in MARKET and sum(g.line is not None for g in past) > 0.8 * len(past):
        off = np.array([g.total - g.line for g in past if g.line is not None])
        shape = scores._shape((off - off.mean()) / off.std())
        ways["close"] = [Total("", g.line + off.mean(), float(off.std()), float(off.std()), 0.0, 0.0, {}, shape) if g.line is not None else None for g in rest]
    bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in (0.3, 0.5, 0.7)]

    def lost(t, came):
        if t is None:
            return np.nan, np.nan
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

    def beside(title, new, old, names):
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in names:
                rows = []
                for job, out, week, _ in got:
                    if job[0] == k and job[1] in sizes and new in out and old in out:
                        a, b = out[new][:, 0], out[old][:, 0]
                        has = np.isfinite(a) & np.isfinite(b)
                        rows.append((job, [b[has], a[has]], [w for w, h in zip(week, has, strict=True) if h]))
                if rows:
                    by[k] = resampled(rows, 1, 0, sizes, seed=661)
            if by:
                body[f"{title}, {sized}"] = {k: told(*v) for k, v in by.items()} | {
                    "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}

    beside("what else was counted", "counted", "before", (*LATER, *FRESH))
    beside("numbers drawn by lot", "counted", "before", (LOTS,))
    beside("beside past closing totals", "both", "lined", MARKET)
    beside("beside the closing total", "counted", "close", MARKET)
    beside("with past closing totals beside the closing total", "both", "close", MARKET)
    body["share of squared error taken off the average"] = share = {}
    for k in NAMES:
        for s in SIZES:
            if some := [r[1] for r in got if r[0][:2] == (k, s)]:
                ways = [w for w in some[0] if w != "average" and all(w in o for o in some)]
                has = [np.isfinite(o["close"][:, 1]) if "close" in ways else np.ones(len(o["average"]), bool) for o in some]
                flat = np.concatenate([o["average"][h, 1] for o, h in zip(some, has, strict=True)]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][h, 1] for o, h in zip(some, has, strict=True)]).mean() / flat) for w in ways}
    body["used"] = {k: {str(s): f"{sum(r[3]['alone'] for r in some)} of {len(some)}" for s in SIZES if (some := [r for r in got if r[0][:2] == (k, s)])} for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(quiet=list(scores.QUIET), hold=adapt.HOLD, clear=adapt.CLEAR, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            print(f"{k:52}{len(some):6}  {some[0].game.contest.season} to {some[-1].game.contest.season}  usual {np.mean([g.total for g in some]):6.1f}",
                  f"lines {sum(g.line is not None for g in some):6}  counted {sum(bool(g.counted) for g in some):6}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
            print("     ", {n: round(float(np.mean([g.counted[n] for g in some if g.counted])), 1) for n in next(g.counted for g in some if g.counted)})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W661")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        if kept.pop("used") != now.pop("used"):
            raise SystemExit("the numbers were not used in the same windows")
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W661 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W661 count is not reproduced")
