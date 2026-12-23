"""W651: what the people who start did before.

    python -m research.climb.did counts
    python -m research.climb.did freeze
    python -m research.climb.did score     # once
    python -m research.climb.did verify

``Played.did`` tells what each person did in a game: points, minutes, strikeouts, shots faced. The filter
keeps each one's average, believes it the sooner the steadier people are in that number, and learns from
results what the averages of those who start are worth. It is one way for shooters, pitchers, goalkeepers,
quarterbacks and bowlers, and it is told nothing of the sport.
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

from . import live, seen
from .newcomers import ROOT, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen49.json", HERE / "results54.json"
SIZES = (100, 400, 1000, 2500)
LATER = 0.45
"""The first games of a history, up to this share, were used to design it. Only later ones are scored."""
GROUPS = {
    "NBA": ("box nba",), "WNBA": ("box wnba",), "men's college basketball": ("box mbb",), "women's college basketball": ("box wbb",),
    "baseball to 1990": ("mlb 1961 1990",), "baseball, 2016 to 2025": ("mlb 2016 2025",), "ice hockey, NHL": ("nhl",),
    "American football, NFL, 2014 to 2026": ("nfl",), "football, Italy, Germany and the Netherlands": ("feet IT1", "feet L1", "feet NL1"),
    "football, six smaller leagues": ("feet BE1", "feet RU1", "feet GR1", "feet SC1", "feet UKR1", "feet DK1"),
    "domestic cricket, women and men": tuple(f"bat domesticcricket/{k}" for k in (
        "cec_female", "rhf_female", "ssm_female", "wod_female", "wtb_female", "rlc_male", "odc_male", "pks_male", "ssh_male")) + ("bat newercricket/hnd_female",),
    "one-day cricket, lesser nations": ("bat newercricket/odms_male", "bat newercricket/odms_female")}
HALF = ("box", "nhl", "mlb 1961")
BASKET = dict(min="minutes", pts="points", reb="rebounds", ast="assists", stl="steals", blk="blocks", tov="turnovers",
              fga="field_goals_attempted", fta="free_throws_attempted")
BAT = dict(pa="b_pa", h="b_h", hr="b_hr", bb="b_w", k="b_k", sb="b_sb", r="b_r")
ARM = {"p outs": "p_ipouts", "p r": "p_r", "p bb": "p_w", "p k": "p_k", "p h": "p_h", "p hr": "p_hr"}


def _rows(names, columns, source, who, what, where):
    """What each person did in each game."""
    out = defaultdict(dict)
    for game, person, *v in duckdb.sql(f"select {what}, {who}, {', '.join(columns)} from {source} where {where}").fetchall():
        out[str(game)].setdefault(str(person), {}).update(zip(names, map(float, v), strict=True))
    return out


def _zero(x):
    return f"coalesce(try_cast({x} as double), 0)"


def _starting(games, arms):
    """The same with who pitches or keeps goal among those who start."""
    return [g._replace(contest=replace(g.contest, people=tuple(
        (*p, arms[g.contest.event, i]) if (g.contest.event, i) in arms else p for i, p in enumerate(g.contest.people)))) for g in games]


def basketball(k):
    did = _rows(BASKET, map(_zero, BASKET.values()), f"read_parquet('{ROOT}/playerbox/{k}-*.parquet', union_by_name=true)",
                "athlete_id", "game_id", "athlete_id is not null and coalesce(minutes, 0) > 0")
    return seen.basketball(k), did


def baseball(first, last):
    when = f"stattype = 'value' and date between '{first}0101' and '{last}1231'"
    names = {**BAT, "xb": None}
    did = _rows(names, [*map(_zero, BAT.values()), f"{_zero('b_d')} + 2 * {_zero('b_t')} + 3 * {_zero('b_hr')}"],
                f"read_csv('{seen._retrosheet('batting')}', all_varchar=true)", "id", "gid", when)
    source = f"read_csv('{seen._retrosheet('pitching')}', all_varchar=true)"
    for game, some in _rows(ARM, map(_zero, ARM.values()), source, "id", "gid", when + " and p_seq = '1'").items():
        for person, v in some.items():
            did[game].setdefault(person, {}).update(v)
    arms = {(g, int(side == "v")): p for g, side, p in duckdb.sql(
        f"select gid, vishome, id from {source} where {when} and p_seq = '1'").fetchall()}
    return _starting(seen.baseball(first, last), arms), did


def hockey():
    names = dict(toi="toi", g="goals", a="assists", sog="shots_on_goal", pm="plus_minus", blk="blocked_shots", hit="hits")
    minutes = "coalesce(try_cast(split_part(toi, ':', 1) as double) + try_cast(split_part(toi, ':', 2) as double) / 60, 0)"
    did = _rows(names, [minutes, *map(_zero, [*names.values()][1:])], f"read_parquet('{ROOT}/skaters/skater_box_*.parquet', union_by_name=true)",
                "player_id", "game_id", "true")
    arms = {}
    source = f"read_parquet(['{ROOT}/oldgoalies/goalie_box_*.parquet', '{ROOT}/goalies/goalie_box_*.parquet'], union_by_name=true)"
    for game, person, side, starts, shots, goals in duckdb.sql(f"""
            select cast(game_id as varchar), cast(player_id as varchar), home_away, starter, {_zero('shots_against')}, {_zero('goals_against')}
            from {source}""").fetchall():
        if shots:
            did[game].setdefault(person, {}).update({"g saved": 0.09 * shots - goals, "g shots": shots})
            if starts:
                arms[game, int(side == "away")] = person
    return _starting(seen.hockey(), arms), did


def gridiron():
    """The quarterbacks alone. What they did is plays, points added by them, and their other plays."""
    moved, rows, did = {"OAK": "LV", "STL": "LA", "SD": "LAC"}, [], defaultdict(dict)
    with (ROOT.parent / "nfl.csv").open() as f:
        for r in csv.DictReader(f):
            if r["home_score"] and int(r["season"]) >= 2014 and r["home_score"] != r["away_score"] and r["home_qb_id"] and r["away_qb_id"]:
                rows.append((r["game_id"], r["gameday"], r["season"], *(moved.get(r[x], r[x]) for x in ("home_team", "away_team")),
                             r["location"] == "Neutral", int(r["home_score"]) - int(r["away_score"]), [r["home_qb_id"]], [r["away_qb_id"]]))
    for path in sorted((ROOT / "nflplayers").glob("players-*.json")):
        if int(path.stem[-4:]) >= 2014:
            for r in json.loads(path.read_text()):
                if r[2] == "QB":
                    did[r[0]][r[1]] = {"plays": r[5], "epa": r[6], "other": r[7]}
    return seen._all(rows), did


def football(league):
    did = _rows(("min", "g", "a"), map(_zero, ("minutes_played", "goals", "assists")),
                f"read_csv('{ROOT}/appearances/appearances.csv.gz', all_varchar=true)", "player_id", "game_id", f"competition_id = '{league}'")
    return seen.football(league), did


def cricket(path):
    did = {}
    with zipfile.ZipFile(ROOT / f"{path}_csv2.zip") as z:
        for name in {*z.namelist()}:
            if not name.endswith("_info.csv") or name.replace("_info", "") not in z.namelist():
                continue
            known = {r[3]: r[4] for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))) if r[:3] == ["info", "registry", "people"]}
            some = defaultdict(lambda: defaultdict(float))
            for r in csv.DictReader(io.StringIO(z.read(name.replace("_info", "")).decode("utf8"))):
                if r["innings"] not in ("1", "2"):
                    continue
                legal, out = not (r["wides"] or r["noballs"]), r["player_dismissed"]
                x, y = (some[known.get(r[c], r[c])] for c in ("striker", "bowler"))
                x["runs"] += int(r["runs_off_bat"])
                x["faced"] += legal
                x["out"] += 0
                if out:
                    some[known.get(out, out)]["out"] += 1
                y["given"] += int(r["runs_off_bat"]) + int(r["wides"] or 0) + int(r["noballs"] or 0)
                y["bowled"] += legal
                y["wickets"] += bool(out) and r["wicket_type"] not in ("run out", "retired hurt")
            for v in some.values():
                if "out" in v:  # Out without a ball faced.
                    v["runs"] += 0
                    v["faced"] += 0
            did[name.split("_")[0]] = {p: dict(v) for p, v in some.items()}
    return seen.cricket(path), did


@lru_cache(8)
def games(k):
    what, *rest = k.split()
    some, did = {"box": basketball, "feet": football, "bat": cricket, "nhl": hockey, "mlb": baseball, "nfl": gridiron}[what](*rest)
    some = _tidy([g._replace(did=did.get(g.contest.event)) for g in some])
    return some[int(LATER * len(some)):] if k.startswith(HALF) else some


def jobs():
    out, rng = [], np.random.default_rng(651)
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
    s = fit(some[:size]).settings
    ways = [replay(some, w)[0][size:] for w in (replace(s, people=(), did={}), replace(s, did={}), s)]
    lost = [np.array([live.lost(g, a, b)[1] for (g, a), (_, b) in zip(ways[0], w, strict=True)]) for w in ways]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, lost, week, {n: v[2] for n, v in s.did.items()}


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for what, new, old in (("did", 2, 1), ("names and did", 2, 0)):
        for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, old, sizes, seed=651) for k in GROUPS
                  if any(r[0][0] == k and r[0][1] in sizes for r in got)}
            body[f"{what}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["steady"] = {k: {n: float(np.median([r[3][n] for r in got if r[0][0] == k and n in r[3]]))
                          for n in sorted({n for r in got if r[0][0] == k for n in r[3]})} for k in GROUPS}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1, 2)] for k in GROUPS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in GROUPS}
    return body


def settings():
    return dict(did=adapt.DID, later=LATER, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in GROUPS.items():
            for k in some:
                g, own = games(k), [j[1] for j in rows if j[4] == k]
                print(f"{name} | {k} {len(g)} games, {g[0].contest.season} to {g[-1].contest.season},",
                      f"with numbers {np.mean([bool(x.did) for x in g]):.3f}, starters among them",
                      f"{np.mean([p in x.did for x in g if x.did for side in x.contest.people for p in side]):.3f}, a side",
                      f"{np.mean([len(s) for x in g for s in x.contest.people]):.1f}, {sorted({n for x in g[:300] for v in (x.did or {}).values() for n in v})}",
                      {s: own.count(s) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W651")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k)
            for a, b in v.items():
                if not isinstance(b, dict) or "delta" not in b:
                    print(f"   {a:46}", b)
                elif "all sizes" in k or a == "mean":
                    print(f"   {a:46} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W651 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W651 count is not reproduced")
