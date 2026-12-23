"""W664: what was not expected of a side's last games comes back a little in its next, on games never looked at for it. See plan62.md.

    python -m research.climb.echo counts
    python -m research.climb.echo freeze
    python -m research.climb.echo score     # once
    python -m research.climb.echo verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import scores
from statseye.scores import Scored

from . import both, enough, seen
from .counted import _ahead
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen62.json", HERE / "results70.json"
SIZES, AFTER, WINDOWS = (100, 400, 1000, 2500), 600, 8
ECHOES = scores.ECHOES


def _nba(first, last):
    out = []
    with (ROOT / "nbaelo/nbaallelo.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["_iscopy"] == "0" and r["lg_id"] == "NBA" and first <= int(r["year_id"]) <= last:
                m, d, y = r["date_game"].split("/")
                us, them, x, z = r["fran_id"], r["opp_fran"], int(r["pts"]), int(r["opp_pts"])
                if r["game_location"] == "A":
                    us, them, x, z = them, us, z, x
                out.append((_game(r["game_id"], _day(f"{y}-{int(m):02}-{int(d):02}"), r["year_id"], us, them, r["game_location"] == "N", x - z), x + z))
    return out


def _wnba():
    return [(_game(str(g), _day(day), str(season), str(h), str(a), False, x - z), x + z) for g, day, season, h, a, x, z in duckdb.sql(f"""
        select game_id, any_value(cast(cast(game_date as date) as varchar)), any_value(season), any_value(team_id) filter (home_away = 'home'),
               any_value(team_id) filter (home_away = 'away'), any_value(team_score) filter (home_away = 'home'), any_value(team_score) filter (home_away = 'away')
        from read_parquet('{ROOT}/playerbox/wnba-*.parquet', union_by_name=true) where season between 2002 and 2013 group by 1""").fetchall() if None not in (h, a, x, z) and x + z]


def _naia():
    from datetime import datetime

    out = {}
    for path in sorted((ROOT / "morebasketball/naia").glob("*.csv")):
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                score, h, a = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", r["score"] or ""), r["home_name"].strip(), r["away_name"].strip()
                if score and score[1] != score[2] and h and a:
                    d = datetime.strptime(r["game_date"].split(" ", 1)[1], "%B %d, %Y").strftime("%Y-%m-%d")
                    x, z = int(score[1]), int(score[2])
                    key = " ".join((d, *sorted((h, a))))
                    out[key] = _game(key, _day(d), path.stem[-4:], h, a, False, x - z), x + z
    return list(out.values())


def _college(folder, files, kept=lambda *_: True):
    """Each game is told by both of its sides, and is taken once."""
    out = {}
    for path in sorted((ROOT / folder).glob(files)):
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                a, b, when = r["team_id"], r["opponent_id"], re.match(r"(\d+)/(\d+)/(\d{4})", r["game_date"] or "")
                if not (a and b and a != b and when and r["team_score"].isdigit() and r["opponent_score"].isdigit() and kept(r["year"], a, b)):
                    continue
                (m, d, y), x, z = when.groups(), int(r["team_score"]), int(r["opponent_score"])
                neutral = r["location"].startswith("Neutral")
                if int(y) not in (int(r["year"]), int(r["year"]) - 1):  # A date typed wrong.
                    continue
                if r["location"].startswith("Away") or neutral and b < a:
                    a, b, x, z = b, a, z, x
                key = " ".join((f"{y}-{int(m):02}-{int(d):02}", *sorted((a, b)), *map(str, sorted((x, z)))))
                out.setdefault(key, (_game(key, _day(key[:10]), r["year"], a, b, neutral, x - z), x + z))
    return list(out.values())


def _below(who):
    """Neither side was of the first level that year."""
    with (ROOT / "morebasketball" / who / "ncaa_divisions.csv").open(encoding="utf8", errors="replace") as f:
        first = {(r[2], r[5]) for r in csv.reader(f) if r[-1] == "I"}
    return _college(f"morebasketball/{who}", "ncaa_games_*.csv", lambda year, a, b: (a, year) not in first and (b, year) not in first)


def _nfl():
    out = []
    with (ROOT / "nflelo/nfl_games.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if 1960 <= int(r["season"]) <= 1998 and r["score1"].isdigit() and r["score2"].isdigit():
                x, z = int(r["score1"]), int(r["score2"])
                out.append((_game(f"{r['date']} {r['team1']} {r['team2']}", _day(r["date"]), r["season"], r["team1"], r["team2"], r["neutral"] == "1", x - z), x + z))
    return out


def _cfb():
    out = []
    with (ROOT / "collegefootball/cfb_games_info.csv").open(encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if int(r["season"]) <= 2012 and r["home_points"].isdigit() and r["away_points"].isdigit():
                x, z = int(r["home_points"]), int(r["away_points"])
                out.append((_game(r["game_id"], _day(r["start_date"][:10]), r["season"], r["home_id"], r["away_id"], r["neutral_site"] == "TRUE", x - z), x + z))
    return out


def _mlb(first, last):
    return [(_game(g, _day(f"{d[:4]}-{d[4:6]}-{d[6:]}"), d[:4], h, a, False, x - z), x + z) for g, d, h, a, x, z in duckdb.sql(f"""
        select gid, date, hometeam, visteam, try_cast(hruns as int), try_cast(vruns as int) from read_csv('{seen._retrosheet('gameinfo')}', all_varchar=true)
        where date between '{first}0101' and '{last}1231' and gametype = 'regular'""").fetchall() if None not in (x, z) and x != z]


def _nhl():
    rows = sorted({r[:6] for r in both._book("bookodds-nhl", 2000) if int(r[1]) < 2016})
    return [(_game(f"{int(at // 86400)} {h} {a}", at, s, h, a, False, int(x - z)), x + z) for at, s, h, a, x, z in rows]


def _soccer(path):
    return [(_game(f"{d} {h} {a}", _day(d), str(s), h, a, False, x - z), x + z) for d, s, h, a, x, z in duckdb.sql(f"""
        select Date::varchar, Season, home, visitor, hgoal::int, vgoal::int from read_csv('{ROOT / path}', nullstr = 'NA', ignore_errors = true)
        where hgoal is not null and vgoal is not null and Date is not null""").fetchall()]


def _plain(rows):
    return [r[:2] for r in rows]


SPORTS = {
    "basketball": {"NBA, 1950 to 1990": lambda: _nba(1950, 1990), "NBA, 1991 to 2008": lambda: _nba(1991, 2008), "WNBA, 2002 to 2013": _wnba,
                   "small-college basketball, NAIA": _naia, "college basketball below the first level, men": lambda: _below("men"),
                   "college basketball below the first level, women": lambda: _below("women")},
    "American football": {"NFL, 1960 to 1998": _nfl, "college football, 2002 to 2012": _cfb},
    "baseball": {"MLB, 1901 to 1924": lambda: _mlb(1901, 1924), "MLB, 1961 to 1974": lambda: _mlb(1961, 1974)},
    "ice hockey": {"NHL, 2011 to 2015": _nhl, "college ice hockey, men": lambda: _college("octonion/hockey", "ncaa_csv_ncaa_games_*.csv")},
    "football": {"football, Italy": lambda: _soccer("engsoccerdata/italy.csv"), "football, Netherlands": lambda: _soccer("engsoccerdata/holland.csv"),
                 "football, Germany": lambda: _soccer("engsoccerdata2/germany.csv"), "college football (soccer), women": lambda: _college("octonion/soccer-w", "ncaa_csv_ncaa_games_*.csv")},
    "cricket": {"one-day cricket, counties and lower nations, men": lambda: _plain(enough._cricket("newercricket/odms_male")),
                "T20 cricket, clubs, women": lambda: _plain(enough._cricket("othercricket/wbb_female", "domesticcricket/cec_female", "domesticcricket/ssm_female",
                                                                            "domesticcricket/wtb_female", "newercricket/wpl_female"))},
}
GROUPS = {k: v for some in SPORTS.values() for k, v in some.items()}
NAMES = tuple(GROUPS)


@lru_cache(4)
def games(name):
    rows = GROUPS[name]()
    held = {g.contest.event: total for g, total in rows}
    return [Scored(g, float(held[g.contest.event])) for g in _tidy([g for g, _ in rows])]


def jobs():
    out, rng = [], np.random.default_rng(664)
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
    if len(past) < max(scores.LEAST, size / 2):
        return None
    ways = {}
    for way, echoes in (("before", None), ("echo", ECHOES)):
        scores.ECHOES = echoes
        ways[way], _ = _ahead(some, size)
    totals = np.array([g.total for g in past])
    bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in (0.3, 0.5, 0.7)]

    def lost(t, came):
        chance = np.clip([t.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if came > b else 1 - p) for p, b in zip(chance, bars, strict=True)]), (came - t.mean) ** 2 / totals.var()

    out = {k: np.array([lost(t, g.total) for t, g in zip(v, rest, strict=True)]) for k, v in ways.items()}
    count, total = len(past) + np.arange(len(rest)), totals.sum() + np.concatenate([[0], np.cumsum([g.total for g in rest])[:-1]])
    out["average"] = np.column_stack([np.full(len(rest), np.nan), (np.array([g.total for g in rest]) - total / count) ** 2 / totals.var()])
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}
    for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {}
        for k in NAMES:
            if rows := [(job, [out["before"][:, 0], out["echo"][:, 0]], week) for job, out, week in got if job[0] == k and job[1] in sizes]:
                by[k] = resampled(rows, 1, 0, sizes, seed=664)

        def mean(some):
            return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

        sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in SPORTS.items() if any(k in by for k in ks)}
        body[f"the echo, {sized}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
        body[f"the echo by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["share of squared error taken off the average"] = share = {}
    for k in NAMES:
        for s in SIZES:
            if some := [r[1] for r in got if r[0][:2] == (k, s)]:
                flat = np.concatenate([o["average"][:, 1] for o in some]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][:, 1] for o in some]).mean() / flat) for w in ("before", "echo")}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(echo=list(scores.ECHO), echoes=list(ECHOES), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            print(f"{k:50}{len(some):6}  {some[0].game.contest.season} to {some[-1].game.contest.season}  usual {np.mean([g.total for g in some]):6.1f}",
                  f"level {np.mean([g.game.margin == 0 for g in some]):.2f}", f"days {len({g.game.contest.at // 86400 for g in some})}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W664")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W664 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W664 count is not reproduced")
