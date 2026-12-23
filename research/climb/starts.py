"""W660: where a game is played, who starts it and what is known of it, for how much is scored. See plan58.md.

    python -m research.climb.starts counts
    python -m research.climb.starts freeze
    python -m research.climb.starts score     # once
    python -m research.climb.starts verify

What is known of a game missed its test and is no longer in ``statseye.scores``. The count was made at commit
769f202, which has the code. Without it, ``verify`` counts what is left.
"""

import csv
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

from statseye import scores
from statseye.adapt import Played
from statseye.scores import Scored, Total, fit

from . import both, did, seen
from .newcomers import ROOT, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen58.json", HERE / "results65.json"
SIZES, AFTER, WINDOWS = (100, 400, 1000, 2500), 600, 8
PLACE = scores.PLACE
PLACES = both.NAMES
"""Those of W659, from scores alone."""
PEOPLE = {"NBA, starters, 2009 to 2024": "box nba", "WNBA, starters, 2014 to 2025": "box wnba", "college basketball, men, starters, 2019 to 2025": "box mbb",
          "college basketball, women, starters, 2021 to 2025": "box wbb", "MLB, starters, 2016 to 2021": "mlb 2016 2021", "NHL, starters, 2017 to 2025": "nhl",
          "NFL, quarterbacks, 2011 to 2024": "nfl", "football, Italy, starters": "feet IT1", "football, Germany, starters": "feet L1",
          "football, Netherlands, starters": "feet NL1"}
NFL, MLB, NBA = (next(k for k in PEOPLE if k.startswith(x)) for x in ("NFL", "MLB", "NBA"))
KNOWN = (NFL, MLB)
HELD = "known" in Scored._fields
LOTS = "WNBA, five numbers drawn by lot"
NAMES = (*PLACES, *PEOPLE, LOTS)


def _scored(game, total, line, known):
    return Scored(game, total, line, known) if HELD else Scored(game, total, line)


def _rows(sql):
    return duckdb.sql(sql).fetchall()


def _gridiron():
    """The NFL with its quarterbacks, the closing total and the weather."""
    moved, rows, done, more = {"OAK": "LV", "STL": "LA", "SD": "LAC"}, [], defaultdict(dict), {}
    with (ROOT.parent / "nfl.csv").open() as f:
        for r in csv.DictReader(f):
            if r["home_score"] and 2011 <= int(r["season"]) <= 2024 and r["home_score"] != r["away_score"] and r["home_qb_id"] and r["away_qb_id"]:
                rows.append((r["game_id"], r["gameday"], r["season"], *(moved.get(r[x], r[x]) for x in ("home_team", "away_team")),
                             r["location"] == "Neutral", int(r["home_score"]) - int(r["away_score"]), [r["home_qb_id"]], [r["away_qb_id"]]))
                inside = r["roof"] in ("dome", "closed")
                more[r["game_id"]] = float(r["home_score"]) + float(r["away_score"]), float(r["total_line"]) if r["total_line"] else None, {
                    "wind": 0.0 if inside or not r["wind"] else float(r["wind"]), "inside": float(inside),
                    "cold": 0.0 if inside or not r["temp"] else max(0.0, 60 - float(r["temp"]))}
    for path in sorted((ROOT / "nflplayers").glob("players-*.json")):
        for r in json.loads(path.read_text()):
            if r[2] == "QB":
                done[r[0]][r[1]] = {"plays": r[5], "epa": r[6], "other": r[7]}
    return _tidy([g._replace(did=done.get(g.contest.event)) for g in seen._all(rows)]), more


def _lined(folder, some, scored):
    """The closing total by the day, the home side and both scores. Which name is whose in the other file is told
    by the games that were the only ones of their day with their scores."""
    rows = both._book(folder, 2000)
    held, mine, alike = defaultdict(list), defaultdict(list), defaultdict(Counter)
    for day, _, home, _, h, a, line in rows:
        held[int(day // 86400), h, a].append((home, line))
    for g in some:
        mine[int(g.contest.at // 86400), *scored[g.contest.event]].append((next(iter(g.contest.home)), g.contest.event))
    for k, v in mine.items():
        if len(v) == len(held.get(k, ())) == 1:
            alike[v[0][0]][held[k][0][0]] += 1
    names, out = {}, {}
    for ours, seen_as in alike.items():
        many = sum(seen_as.values())
        names[ours] = {n for n, c in seen_as.items() if c > 0.1 * many}  # A side may have moved or been named twice.
    for k, v in mine.items():
        for ours, event in v:
            there = [line for home, line in held.get(k, ()) if home in names.get(ours, ())]
            if len(there) == 1 and sum(x == ours for x, _ in v) == 1:
                out[event] = there[0]
    return out


@lru_cache(4)
def games(name):
    if name in PLACES:
        return [g._replace(line=None) for g in both.games(name)]
    if name == LOTS and not HELD:
        return games(next(k for k in PEOPLE if k.startswith("WNBA")))
    if name == LOTS:
        rng = random.Random(660)
        return [g._replace(known={f"lot {i}": rng.gauss(0, 1) for i in range(5)}) for g in games(next(k for k in PEOPLE if k.startswith("WNBA")))]
    k = PEOPLE[name]
    if k == "nfl":
        some, more = _gridiron()
    else:
        some = did.games.__wrapped__(k)
        if k.startswith("box"):
            scored = {str(g): (h, a) for g, h, a in _rows(f"""select game_id, any_value(team_score) filter (home_away = 'home'),
                any_value(team_score) filter (home_away = 'away') from read_parquet('{ROOT}/playerbox/{k[4:]}-*.parquet', union_by_name=true) group by 1""")}
        elif k == "nhl":
            scored = {str(g): (h or 0, a or 0) for g, h, a in _rows(f"""select game_id, sum(goals) filter (home_away = 'home'), sum(goals) filter (home_away = 'away')
                from read_parquet('{ROOT}/skaters/skater_box_*.parquet', union_by_name=true) group by 1""")}
        elif k.startswith("mlb"):
            rows = _rows(f"select gid, hruns, vruns, temp, windspeed from read_csv('{seen._retrosheet('gameinfo')}', all_varchar=true) where date >= '20160101'")
            scored = {g: (float(h), float(a)) for g, h, a, *_ in rows if h and a}
            air = {g: {n: float(v) for n, v, low in (("temp", t, 20), ("wind", w, -1)) if v and v.lstrip("-").isdigit() and float(v) > low} for g, _, _, t, w in rows}
        else:
            scored = {g: (h, a) for g, h, a in _rows(f"""select game_id, try_cast(home_club_goals as double), try_cast(away_club_goals as double)
                from read_csv('{ROOT}/transfermarkt/games.csv.gz', all_varchar=true) where competition_id = '{k[5:]}'""")}
        scored = {e: tuple(map(float, v)) for e, v in scored.items() if None not in v}
        last = {"box nba": 2024, "nhl": 20252026}.get(k, 2025)
        some = [g for g in some if g.contest.event in scored and int(g.contest.season) <= last]
        line = _lined({"box nba": "bookodds-nba", "mlb 2016 2021": "bookodds"}[k], some, scored) if k in ("box nba", "mlb 2016 2021") else {}
        more = {g.contest.event: (sum(scored[g.contest.event]), line.get(g.contest.event), air.get(g.contest.event, {}) if k.startswith("mlb") else {}) for g in some}
    usual = float(np.median([more[g.contest.event][0] for g in some]))
    return [_scored(Played(g.contest, g.margin, g.ready, did=g.did), t, x if x and 0.6 * usual < x < 1.6 * usual else None, facts)
            for g in some for t, x, facts in [more[g.contest.event]]]


def jobs():
    out, rng = [], np.random.default_rng(660)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 300:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def _bare(some, *without):
    for what in without:
        if what == "known" and not HELD:
            continue
        some = [g._replace(game=g.game._replace(did=None)) if what == "did" else g._replace(**{what: {} if what == "known" else None}) for g in some]
    return some


def _ahead(some, size):
    """Every game after the first ``size``, forecast from all that was out by then."""
    start = some[size].game.contest.at
    found = fit([g for g in some[:size] if g.game.ready <= start])
    model, i, out = found.model(), 0, []
    done = sorted((g for g in some if g.game.ready > start), key=lambda g: (g.game.ready, g.game.contest.event))
    for g in some[size:]:
        while i < len(done) and done[i].game.ready <= g.game.contest.at:
            model.learn(done[i])
            i += 1
        out.append(model.forecast(*((g.game.contest, g.known) if HELD else (g.game.contest,))).total)
    return out, sorted(found.sport.usual) if HELD else []


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    if name == LOTS and not HELD:
        return None
    some = sorted(games(name)[at:at + size + after], key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    ways, used = {}, []
    try:
        scores.PLACE = None
        if name != LOTS:
            ways["before"], _ = _ahead(_bare(some, "did", "known", "line"), size)
        scores.PLACE = PLACE
        if name != LOTS:
            ways["place"], _ = _ahead(_bare(some, "did", "known", "line"), size)
        if name in PEOPLE or name == LOTS:
            ways["people"], _ = _ahead(_bare(some, "known", "line"), size)
        if HELD and (name in KNOWN or name == LOTS):
            ways["known"], used = _ahead(_bare(some, "line"), size)
        if name in (NBA, *KNOWN):
            ways["lined"], _ = _ahead(some, size)
    finally:
        scores.PLACE = PLACE
    totals = np.array([g.total for g in past])
    if name in (NBA, *KNOWN) and sum(g.line is not None for g in past) > 0.8 * len(past):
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
            rows, by = [], {}
            for job, out, week, _ in got:
                if job[0] in names and new in out and old in out:
                    a, b = out[new][:, 0], out[old][:, 0]
                    has = np.isfinite(a) & np.isfinite(b)
                    rows.append((job, [b[has], a[has]], [w for w, h in zip(week, has, strict=True) if h]))
            for k in names:
                if any(r[0][0] == k and r[0][1] in sizes for r in rows):
                    by[k] = resampled([r for r in rows if r[0][0] == k], 1, 0, sizes, seed=660)
            if by:
                body[f"{title}, {sized}"] = {k: told(*v) for k, v in by.items()} | {
                    "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}

    beside("the place", "place", "before", PLACES)
    beside("who starts", "people", "place", tuple(PEOPLE))
    beside("what is known", "known", "people", KNOWN)
    beside("numbers drawn by lot", "known", "people", (LOTS,))
    beside("all beside before", "known", "before", KNOWN)
    beside("who starts beside before", "people", "before", tuple(PEOPLE))
    beside("all beside the closing total", "known", "close", KNOWN)
    beside("who starts beside the closing total", "people", "close", (NBA,))
    beside("all with past closing totals beside the closing total", "lined", "close", (NBA, *KNOWN))
    body["share of squared error taken off the average"] = share = {}
    for k in NAMES:
        for s in SIZES:
            if some := [r[1] for r in got if r[0][:2] == (k, s)]:
                has = [np.isfinite(o["close"][:, 1]) if "close" in o else np.ones(len(o["average"]), bool) for o in some]
                flat = np.concatenate([o["average"][h, 1] for o, h in zip(some, has, strict=True)]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][h, 1] for o, h in zip(some, has, strict=True)]).mean() / flat)
                                                   for w in some[0] if w != "average" and all(w in o for o in some)}
    body["what was used"] = {k: dict(Counter(n for r in got if r[0][0] == k for n in r[3])) | {"of": sum(r[0][0] == k for r in got)} for k in (*KNOWN, LOTS)}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(place=list(PLACE), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in (*PEOPLE, LOTS):
            some = games(k)
            print(f"{k:52}{len(some):6}  {some[0].game.contest.season} to {some[-1].game.contest.season}  usual {np.mean([g.total for g in some]):6.1f}",
                  f"lines {sum(g.line is not None for g in some):6}  known {sum(bool(g.known) for g in some):6}  did {sum(bool(g.game.did) for g in some):6}",
                  dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        from .ground import show

        if RESULT.exists():
            raise SystemExit("already scored for W660")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        if not HELD:
            kept, now = ({k: v for k, v in body.items() if k.startswith(("the place", "who starts"))} | {"share": {
                k: {s: {w: x for w, x in ways.items() if w in ("before", "place", "people", "close")} for s, ways in v.items()}
                for k, v in body["share of squared error taken off the average"].items() if k != LOTS}} for body in (kept, now))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W660 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W660 count is not reproduced")
