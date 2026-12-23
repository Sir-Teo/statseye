"""W669: margins two apart within a total, trust in what is usual found by past games, and sides that score by themselves. See plan66.md.

    python -m research.climb.alone counts
    python -m research.climb.alone freeze
    python -m research.climb.alone score     # once
    python -m research.climb.alone verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from functools import cache, partial
from pathlib import Path

import duckdb
import numpy as np

from statseye import exact, scores
from statseye.scores import Scored

from . import seen
from .exactly import FAR, RHOS, SHARES, _forecasts, _low, _poisson
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen66.json", HERE / "results74.json"
SIZES, AFTER, WINDOWS = (100, 400, 1000, 2500), 600, 6
WAYS = ("Dixon and Coles", "as before", "two apart", "and trusted", "and alone")
WHAT = {"exact score, all three against before": (4, 1), "exact score, margins two apart": (2, 1), "exact score, trust found by past games": (3, 2), "exact score, sides that score by themselves": (4, 3),
        "exact score, against Dixon and Coles": (4, 0), "beating a total, trust found by past games": (6, 5), "beating a margin, against the margin's own forecast": (8, 7)}


def _soccer(file, first, last, neutral="false"):
    return [(_game(f"{d} {h} {a}", _day(d), str(s), h, a, bool(n), x - z), x + z) for d, s, h, a, x, z, n in duckdb.sql(f"""
        select Date::varchar, Season, home, visitor, hgoal::int, vgoal::int, {neutral} from read_csv('{ROOT / file}', nullstr = 'NA', all_varchar = true)
        where hgoal is not null and vgoal is not null and Date is not null and Season::int between {first} and {last}""").fetchall()]


def _nations():
    return [(_game(f"{d} {h} {a}", _day(d), d[:4], h, a, n == "TRUE", x - z), x + z) for d, h, a, x, z, n in duckdb.sql(f"""
        select date, home_team, away_team, home_score::int, away_score::int, upper(neutral) from read_csv('{ROOT / "internationals/results.csv"}', nullstr = 'NA', all_varchar = true)
        where home_score is not null and away_score is not null and date < '1991'""").fetchall()]


def _aba():
    out = []
    with (ROOT / "nbaelo/nbaallelo.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["_iscopy"] == "0" and r["lg_id"] == "ABA":
                (m, d, y), us, them, x, z = r["date_game"].split("/"), r["fran_id"], r["opp_fran"], int(r["pts"]), int(r["opp_pts"])
                if r["game_location"] == "A":
                    us, them, x, z = them, us, z, x
                out.append((_game(r["game_id"], _day(f"{y}-{int(m):02}-{int(d):02}"), r["year_id"], us, them, r["game_location"] == "N", x - z), x + z))
    return out


def _euro():
    """No dates are given. The games of a side are numbered, and are put a week apart."""
    rows = defaultdict(dict)
    for cup in ("euroleague", "eurocup"):
        for path in sorted((ROOT / "morebasketball/euro").glob(f"{cup}_games_*.csv")):
            with path.open(encoding="utf8", errors="replace") as f:
                for r in csv.reader(f):
                    if len(r) > 10 and r[9].isdigit() and r[10].isdigit() and r[4] in ("home", "away"):
                        rows[cup, r[0], r[8]][r[4]] = r[1], int(r[2]), int(r[9]), int(r[10])
    out = []
    for (cup, year, code), v in rows.items():
        if len(v) == 2 and v["home"][2] != v["home"][3]:
            (h, i, x, z), (a, j, *_) = v["home"], v["away"]
            out.append((_game(f"{cup} {year} {code}", _day(f"{year}-10-15") + 7 * 86400 * max(i, j), year, h, a, False, x - z), x + z))
    return out


def _nfl():
    out = []
    with (ROOT / "nflelo/nfl_games.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if int(r["season"]) < 1960 and r["score1"].isdigit() and r["score2"].isdigit():
                x, z = int(r["score1"]), int(r["score2"])
                out.append((_game(f"{r['date']} {r['team1']} {r['team2']}", _day(r["date"]), r["season"], r["team1"], r["team2"], r["neutral"] == "1", x - z), x + z))
    return out


def _college():
    out = {}
    for k, d, s, h, a, x, z in duckdb.sql(f"""select contest_id, date, season, team_name, opponent, team_score, opponent_score
                            from read_parquet('{ROOT}/collegefootball-all/*.parquet', union_by_name=true)
                            where contest_id is not null and season between 2021 and 2024 and team_score is not null and opponent_score is not null
                            order by contest_id, team_id""").fetchall():
        text, day = str(a).strip(), re.match(r"(\d+)/(\d+)/(\d{4})", str(d))
        away, neutral = text.startswith("@"), " @" in text.lstrip("@ ")
        a = text.lstrip("@ ").split(" @")[0]
        out.setdefault(str(k), {})[neutral or not away, h] = (day.groups(), str(s), a, neutral, int(x), int(z))
    done = []
    for k, v in out.items():
        if len(v) == 2:  # Told by both sides, each by its own whole name.
            (home, (day, s, _, neutral, x, z)), (away, _) = sorted(v.items(), key=lambda i: (not i[0][0], i[0][1]))
            done.append((_game(k, _day(f"{day[2]}-{day[0]}-{day[1]}"), s, home[1], away[1], neutral, x - z), x + z))
    return done


def _rugby(kind):
    out = {}
    for path in sorted((ROOT / "octonion/rugby").glob("world_rugby_csv_matches_*.csv")):
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.reader(f):
                if r[22] == kind and r[18] == "C" and r[16].isdigit() and r[17].isdigit() and r[10] != r[13]:
                    x, z, at = int(r[16]), int(r[17]), float(r[6]) / 1000
                    held = path.stem[-4:]
                    day = datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d")
                    out[r[0]] = _game(r[0], _day(day), held, r[11], r[14], (r[5] or r[11]) != r[11], x - z), x + z
    return [*out.values()]


def _mlb():
    return [(_game(g, _day(f"{d[:4]}-{d[4:6]}-{d[6:]}"), d[:4], h, a, False, x - z), x + z) for g, d, h, a, x, z in duckdb.sql(f"""
        select gid, date, hometeam, visteam, try_cast(hruns as int), try_cast(vruns as int) from read_csv('{seen._retrosheet('gameinfo')}', all_varchar=true)
        where date > '2022' and gametype = 'regular'""").fetchall() if None not in (x, z) and x != z]


SPORTS = {
    "football": {"football, England, 1946 to 2003": lambda: _soccer("engsoccerdata2/england.csv", 1946, 2003), "football, Spain, 1928 to 2008": lambda: _soccer("engsoccerdata2/spain.csv", 1928, 2008),
                 "football, FA Cup": lambda: _soccer("engsoccerdata/facup.csv", 1871, 2018, "neutral is not null"), "football, nations, 1872 to 1990": _nations},
    "American football": {"NFL, 1920 to 1959": _nfl, "college football, all levels, 2021 to 2024": _college},
    "basketball": {"ABA, 1968 to 1976": _aba, "basketball, EuroLeague and EuroCup": _euro},
    "rugby": {"rugby union between nations, men": lambda: _rugby("mru"), "rugby sevens between nations, men": lambda: _rugby("mrs")},
    "baseball": {"MLB, 2022 to 2026": _mlb},
}
NAMES = tuple(k for v in SPORTS.values() for k in v)


@cache
def games(name):
    held = {r[0].contest.event: r for r in next(v[name] for v in SPORTS.values() if name in v)()}
    return [Scored(g, float(held[g.contest.event][1])) for g in _tidy([g for g, _ in held.values()])]


def jobs(names=NAMES, games=games, windows=WINDOWS):
    out, rng = [], np.random.default_rng(669)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 250:
                room = n - size - after
                many = min(windows, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job, games=games):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted((g._replace(line=None, counted=None) for g in games(name)[at:at + size + after]), key=lambda g: (g.game.contest.at, g.game.contest.event))
    asked = some[size].game.contest.at
    past, rest = [g for g in some[:size] if g.game.ready <= asked], some[size:]
    if len(past) < size / 2:
        return None
    inside = {g.game.contest.event for g in past}
    lands, ahead = {}, {}
    trust = scores.TRUST
    try:
        for way, trusts, ties, alone in (("as before", (), True, False), ("two apart", (), False, False), ("and trusted", trust, False, False), ("and alone", trust, False, True)):
            scores.TRUST, exact.TIES, exact.ALONE = trusts, ties, alone
            found = scores.fit(past)
            lands[way] = exact.learn(found)
            if bool(trusts) not in ahead:
                model, waiting, told_ = found.model(), sorted((g for g in some if g.game.contest.event not in inside), key=lambda g: (g.game.ready, g.game.contest.event)), []
                for g in rest:
                    while waiting and waiting[0].game.ready <= g.game.contest.at:
                        model.learn(waiting.pop(0))
                    told_.append(model.forecast(g.game.contest))
                ahead[bool(trusts)] = told_
        table = lands["and alone"].table

        def came(g):
            return int(g.total + g.game.margin) // 2, int(g.total - g.game.margin) // 2

        def cell(h, a):
            return (h - table.low) * (table.high - table.low + 1) + a - table.low if max(h, a) <= table.high and min(h, a) >= table.low else None

        rho = 0.0
        if table.low == 0 and np.mean([g.total for g in past]) < 15:
            skip = int(scores.WARM * len(past))
            before = _forecasts(scores.Scores(found.winner.settings, found.sport), past)[skip:]
            moved = np.array([_low(table, f)[cell(*came(g))] for f, g in zip(before, past[skip:], strict=True)])
            rho = float(RHOS[np.argmax([np.log(np.maximum(1 + r * moved, 0.01)).sum() for r in RHOS])])
        total_bars = np.floor(np.quantile([g.total for g in past], SHARES)) + 0.5
        margin_bars = np.floor(np.quantile([g.game.margin for g in past], SHARES)) + 0.5

        def bars(chances, value, at):
            p = np.clip(chances, 1e-6, 1 - 1e-6)
            return -np.log(np.where(value > at, p, 1 - p)).mean()

        out = []
        for old, new, g in zip(ahead[False], ahead[True], rest, strict=True):
            i, ways = cell(*came(g)), {}
            coles = _poisson(table, new) * (np.maximum(1 + rho * _low(table, new), 0.01) if rho else 1)
            ways["Dixon and Coles"] = coles / coles.sum()
            for way, land in lands.items():
                exact.TIES = way == "as before"
                ways[way] = land.of(new if way.startswith("and") else old).chances
            row = [-np.log(max(ways[w][i], FAR) if i is not None else FAR) for w in WAYS]
            row += [bars([f.total.above(b) for b in total_bars], g.total, total_bars) for f in (old, new)]
            row += [bars([new.winner.above(b) for b in margin_bars], g.game.margin, margin_bars), bars([ways["and alone"][table.margin > b].sum() for b in margin_bars], g.game.margin, margin_bars)]
            out.append(row)
    finally:
        scores.TRUST, exact.TIES, exact.ALONE = trust, False, True
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, np.array(out), week, lands["and alone"].alone


def measure(sports=SPORTS, games=games, windows=WINDOWS):
    names = tuple(k for v in sports.values() for k in v)
    with ProcessPoolExecutor(12) as ran:
        got = sorted((r for r in ran.map(partial(one, games=games), sorted(jobs(names, games, windows), key=lambda j: -j[1])) if r), key=lambda r: (names.index(r[0][0]), r[0][1:]))
    body = {}
    for what, (new, old) in WHAT.items():
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in names:
                if rows := [(job, [x[:, old], x[:, new]], week) for job, x, week, _ in got if job[0] == k and job[1] in sizes]:
                    by[k] = resampled(rows, 1, 0, sizes, seed=669)

            def mean(some):
                return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

            sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in sports.items() if any(k in by for k in ks)}
            body[f"{what}, {sized}"] = {str(k): told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
            body[f"{what} by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["mean loss of the exact score: " + ", ".join(WAYS)] = {str(k): np.mean([x[:, :5].mean(0) for j, x, *_ in got if j[0] == k], axis=0).tolist() for k in names}
    body["how far sides score by themselves"] = {str(k): float(np.mean([r[3] for r in got if r[0][0] == k])) for k in names}
    body["counted"] = {str(k): sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def settings():
    return dict(trust=list(scores.TRUST), parts=scores.PARTS, ties=exact.TIES, alone=exact.ALONE, sure=exact.SURE, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            whole = np.mean([(g.total + g.game.margin) % 2 == 0 and abs(g.game.margin) <= g.total for g in some])
            sides = len({s for g in some for s in (*g.game.contest.home, *g.game.contest.away) if s.startswith("team:")})
            print(f"{k:45}{len(some):7} sides {sides:5} total {np.mean([g.total for g in some]):6.1f} home by {np.mean([g.game.margin for g in some]):5.2f}, neutral {np.mean([g.game.contest.neutral for g in some]):.2f}, whole {whole:.3f}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W669")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W669 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W669 count is not reproduced")
