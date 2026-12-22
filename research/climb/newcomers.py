"""W617: settings found from a history alone, in sports the project had not met."""

import csv
import io
import json
import os
import sys
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye.skill import Contest

from . import windows
from .adapt import pooled
from .blend import interval
from .selftune import FAR, FEWEST, MANY, NEAR, Played, begin, replay, settle, surprise

HERE, ROOT = Path(__file__).parent, Path(".data/extra")
FROZEN, RESULT = HERE / "frozen22.json", HERE / "results24.json"
SIZES, MOST, BLOCKS = (1000, 2500, 6000), 3000, 4
NEW = {"nba to 2015": ["nba-old"], "internationals": ["internationals"], "wnba": ["wnba"],
       "college basketball": ["college-basketball"], "college football": ["college-football"],
       "cricket": ["t20s", "ntb", "ipl", "bbl"]}


def _day(text):
    text = text.replace("/", "-")[:10]
    return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC).timestamp()


def _game(event, at, season, home, away, neutral, margin):
    sides = [{"team:" + str(x): 1.0} for x in (home, away)]
    return Played(Contest(str(event), at, str(season), *sides, bool(neutral)), float(margin), at + 80000)


def _espn(path):
    return [_game(*r[:1], _day(str(r[1])), *r[2:6], r[6] - r[7]) for r in duckdb.sql(f"""
        select distinct on (game_id) game_id, game_date, season, home_id, away_id, neutral_site,
               home_score, away_score
        from read_parquet('{ROOT}/{path}', union_by_name=true)
        where status_type_completed and season_type in (2, 3) and season <= 2026
          and home_score + away_score > 0 and home_score <> away_score and home_id > 0 and away_id > 0
        order by game_id""").fetchall()]


def _cricket(which):
    out = []
    with zipfile.ZipFile(ROOT / f"cricket/{which}_csv2.zip") as z:
        for name in sorted(z.namelist()):
            if not name.endswith("_info.csv"):
                continue
            seen, teams = {}, []
            for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                if r[:2] == ["info", "team"]:
                    teams.append(r[2])
                elif r[0] == "info" and len(r) == 3:
                    seen.setdefault(r[1], r[2])
            won = seen.get("winner") or seen.get("eliminator")
            if won in teams and len(teams) == 2:
                teams.sort()  # Nobody is at home, and the order says nothing.
                out.append(_game(name.split("_")[0], _day(seen["date"]), seen["season"], *teams, True,
                                 1 if won == teams[0] else -1))
    return out


@lru_cache(2)
def games(league):
    out = []
    if league == "nba-old":
        with (ROOT / "nbaelo/nbaallelo.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["_iscopy"] == "0":
                    m, d, y = map(int, r["date_game"].split("/"))
                    side = -1 if r["game_location"] == "A" else 1
                    who = (r["fran_id"], r["opp_fran"])[::side]
                    out.append(_game(r["game_id"], datetime(y, m, d, tzinfo=UTC).timestamp(), r["year_id"],
                                     *who, r["game_location"] == "N", side * (int(r["pts"]) - int(r["opp_pts"]))))
        out = [g for g in out if g.margin]
    elif league == "internationals":
        with (ROOT / "internationals/results.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["date"] >= "1990" and r["home_score"].isdigit() and r["away_score"].isdigit():
                    out.append(_game("-".join((r["date"], r["home_team"], r["away_team"])), _day(r["date"]),
                                     r["date"][:4], r["home_team"], r["away_team"], r["neutral"] == "TRUE",
                                     int(r["home_score"]) - int(r["away_score"])))
    elif league == "wnba":
        out = _espn("wnba/wnba_schedule_master.parquet")
    elif league == "college-basketball":
        out = _espn("collegeball/*.parquet")
    elif league == "college-football":
        with (ROOT / "collegefootball/cfb_games_info.csv").open(encoding="latin-1") as f:
            for r in csv.DictReader(f):
                p = [r[k].split(".")[0] for k in ("home_points", "away_points")]
                if all(x.isdigit() for x in p) and p[0] != p[1]:
                    out.append(_game(r["game_id"], _day(r["start_date"]), r["season"], r["home_team"],
                                     r["away_team"], r["neutral_site"].upper() == "TRUE", int(p[0]) - int(p[1])))
    else:
        out = _cricket(f"{league}_male")
    return _tidy(out)


def bare(s):
    """What ``fit`` found without what later rounds put on top: draws learned, and newcomers."""
    return replace(s, ends=(), kinds={**s.kinds, "team": replace(s.kinds["team"], new=0.0, meet=0.0)})


def _tidy(out):
    seen = Counter(g.contest.event for g in out)
    out = [g for g in out if seen[g.contest.event] == 1 and g.contest.home.keys() != g.contest.away.keys()]
    return _ordered(sorted(out, key=lambda g: (g.contest.at, g.contest.event)))


def _ordered(out):
    """A season's name must not go back and forth: it is told again from when each one begins."""
    last, done = None, []
    began = {}
    for g in out:
        began.setdefault(g.contest.season, g.contest.at)
    for g in out:
        name = g.contest.season
        if last is not None and began[name] < began[last]:
            name = last
        last = name
        done.append(g if name == g.contest.season else g._replace(
            contest=Contest(g.contest.event, g.contest.at, name, g.contest.home, g.contest.away,
                            g.contest.neutral)))
    return done


def blocks(n, size):
    """Up to four windows, none sharing a game, spread evenly over the history."""
    after = min(MOST, size)
    fits = min(BLOCKS, n // (size + after))
    if not fits and n >= size + 400:
        return [(0, n - size)]
    gap = (n - fits * (size + after)) // max(1, fits)
    return [(i * (size + after + gap), after) for i in range(fits)]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    part = games(league)[at:at + size + after]
    learn = part[:size]
    s = begin(learn, home=sport != "cricket")
    found = settle(learn, s)
    lost = [np.array([surprise(g, f) for g, f in replay(part, x)[0][size:]]) for x in (s, found)]
    week = [(league, int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7))
            for g in part[size:]]
    return job, lost, week, s.scale


def jobs():
    return [(sport, k, size, at, after) for sport, ks in NEW.items() for k in ks for size in SIZES
            for at, after in blocks(len(games(k)), size)]


def measure():
    by, out = {}, {}
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, jobs()))
    for sport in NEW:
        some = [r for r in got if r[0][0] == sport]
        a, b = (np.concatenate([r[1][i] for r in some]) for i in (0, 1))
        week = [w for r in some for w in r[2]]
        by[sport] = b - a, week
        out[sport] = dict(counted=len(a), windows=len(some), start=float(a.mean()), found=float(b.mean()),
                          delta=float((b - a).mean()),
                          interval=interval([(None, None, None, w) for w in week], b - a),
                          sizes={str(z): float(np.concatenate([r[1][1] - r[1][0] for r in some if r[0][2] == z]).mean())
                                 for z in SIZES if any(r[0][2] == z for r in some)},
                          each=[[*r[0][1:], float((r[1][1] - r[1][0]).mean())] for r in some])
    out["mean"] = dict(delta=float(np.mean([d.mean() for d, _ in by.values()])), interval=pooled(by))
    return out


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for sport, ks in NEW.items():
            for k in ks:
                g = games(k)
                day = lambda x: datetime.fromtimestamp(x.contest.at, UTC).date()  # noqa: E731
                print(sport, k, len(g), day(g[0]), day(g[-1]), "teams", len({t for x in g for t in x.contest.home}),
                      "seasons", len({x.contest.season for x in g}), "neutral",
                      round(np.mean([x.contest.neutral for x in g]), 3), "scale at first",
                      round(begin(g[:1000]).scale, 2), {z: len(blocks(len(g), z)) for z in SIZES})
        for k in ("nba", "nfl", "I1", "nhl", "mlb"):
            rows, s = windows.games((k, True))
            print("scale", k, round(s.scale, 2), "from its own scores", round(begin(rows[:1000]).scale, 2))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(fewest=FEWEST, many=MANY, near=NEAR, far=FAR, sizes=SIZES,
                                          blocks=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W617")
        held = json.loads(FROZEN.read_text())
        assert held["blocks"] == [list(j) for j in jobs()]
        assert [held[k] for k in ("fewest", "many", "near", "far")] == [FEWEST, MANY, NEAR, FAR]
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print("MEAN", body["mean"])
        for sport, r in body.items():
            if sport != "mean":
                print(f"{sport:19}", r["counted"], round(r["start"], 5), round(r["found"], 5), round(r["delta"], 5),
                      [round(x, 5) for x in r["interval"]], {k: round(x, 4) for k, x in r["sizes"].items()})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        for body in (kept, now):  # A window's league is a name, and is compared apart.
            for sport in NEW:
                body[sport]["each"] = [r[1:] for r in body[sport]["each"]]
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W617 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W617 count is not reproduced")
