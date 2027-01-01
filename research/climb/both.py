"""W659: what both sides score, learned by any sport from its own past. See plan57.md.

    python -m research.climb.both counts
    python -m research.climb.both freeze
    python -m research.climb.both score     # once
    python -m research.climb.both verify
"""

import csv
import gzip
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
from statseye.adapt import Played
from statseye.scores import Scored, Total, fit
from statseye.skill import DAY, Contest
from statseye_lab.totals import Totals

from . import asked
from .newcomers import ROOT, _day
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen57.json", HERE / "results63.json"
SIZES = (100, 400, 1000, 2500)
AFTER, WINDOWS = 600, 8
RIGHT = asked() not in ("both", "both_ships")
"""The first two counts were made without seeing what is wrong in three of the files of prices. They are kept as they were made."""
if asked() in ("both", "both_ships", "both_right"):
    scores.PLACE = None  # As it was before W660.
MARKET = ("NBA, 2016 to 2021", "NFL, 2011 to 2024", "NHL, 2016 to 2021", "MLB, 2016 to 2021")
LATER = {  # Used in design up to the year before.
    "college basketball, men, 2011 to 2024": 2011, "college football, 2013 to 2020": 2013, "Australian football, 1996 to 2025": 1996,
    "football, nations, 1991 to 2025": 1991, "college field hockey, 2010 to 2017": 2010,
}
FRESH = ("college basketball, women, 2001 to 2024", "football, women, nations", "football, Belgium", "football, France", "football, Greece",
         "football, Portugal", "football, Scotland", "football, Turkey", "rugby union, four leagues", "handball, Germany", "college baseball, 2012 to 2024")
NAMES = (*MARKET, *LATER, *FRESH)
WAYS = ("average", "before", "found", "lined", "close")
"""The average so far; ``Totals`` with nothing tuned; what is asked about; the same with past closing totals; the closing total."""


def _query(sql):
    return [(_day(str(d)), str(s), str(h), str(a), float(x), float(y), None) for d, s, h, a, x, y in duckdb.sql(sql).fetchall()]


def _book(folder, since):
    """Games with their closing total. ``RIGHT`` puts right what is wrong in these files. The one of baseball holds the
    visitors of a game beside the home side of the one before, and some games early in a year carry the year before."""
    rows, out = json.loads(next((ROOT / folder).glob("*.json")).read_text()), []
    late = RIGHT and folder == "bookodds"
    for r, before in zip(rows, [None, *rows], strict=False):
        if late and (before is None or before["season"] != r["season"]):
            continue
        try:
            # Of baseball, what is called away here is the home side. Its visitor, called home, and the total are in the row before.
            home, away = ((r, "away"), (before, "home")) if late else ((r, "home"), (r, "away"))
            h, a, d = float(home[0][f"{home[1]}_final"]), float(away[0][f"{away[1]}_final"]), str(int(home[0]["date"]))
            line = float((before if late else r)["close_over_under"])
        except (TypeError, ValueError):
            continue
        season = int(r["season"])
        late_end = {"bookodds-nba": "1012", "bookodds-nhl": "1001"}.get(folder, "")  # In 2020 they played on until then.
        if RIGHT and late_end and int(d[:4]) == season and d[4:] < (late_end if season == 2019 else "0701"):
            d = f"{season + 1}{d[4:]}"
        if season >= since:
            out.append((_day(f"{d[:4]}-{d[4:6]}-{d[6:]}"), str(season), home[0][f"{home[1]}_team"], away[0][f"{away[1]}_team"], h, a, line))
    return out


def _schedule(folder, first, last):
    files = [str(p) for y in range(first, last + 1) for p in (ROOT / folder).glob(f"*_schedule_{y}.parquet")]
    return _query(f"""select substr(date::varchar, 1, 10), regexp_extract(filename, '(\\d{{4}})\\.parquet', 1), home_id, away_id, home_score, away_score
                      from read_parquet({files}, filename = true, union_by_name = true)
                      where status_type_completed and try_cast(home_score as double) + try_cast(away_score as double) > 0""")


def _raw(name):
    """Day, season, home, away, both scores and the closing total."""
    if name.startswith("NBA"):
        return _book("bookodds-nba", 2016)
    if name.startswith("NHL"):
        return _book("bookodds-nhl", 2016)
    if name.startswith("MLB"):
        return _book("bookodds", 2016)
    if name.startswith("NFL"):
        with (ROOT.parent / "nfl.csv").open() as f:
            return [(_day(r["gameday"]), r["season"], r["home_team"], r["away_team"], float(r["home_score"]), float(r["away_score"]),
                     float(r["total_line"]) if r["total_line"] else None) for r in csv.DictReader(f) if r["home_score"] and 2011 <= int(r["season"]) <= 2024]
    if name.startswith("college basketball"):
        return _schedule("collegewomen", 2001, 2024) if "women" in name else _schedule("collegeball", 2011, 2024)
    if name.startswith("college football"):
        return _query(f"""select substr(start_date, 1, 10), season, home_team, away_team, home_points::double, away_points::double
                          from read_csv('{ROOT / "collegefootball/cfb_games_info.csv"}', nullstr = 'NA', all_varchar = true, ignore_errors = true)
                          where try_cast(home_points as double) is not null and try_cast(away_points as double) is not null and season::int >= 2013""")
    if name.startswith("Australian"):
        out = []
        for p in sorted((ROOT / "afl").glob("matches_*.csv")):
            with p.open() as f:
                for r in csv.DictReader(f):
                    try:
                        a, b = (6 * float(r[f"team_{i}_final_goals"]) + float(r[f"team_{i}_final_behinds"]) for i in (1, 2))
                    except ValueError:
                        continue
                    if int(r["year"]) >= 1996:
                        out.append((_day(r["date"]), r["year"], r["team_1_team_name"], r["team_2_team_name"], a, b, None))
        return out
    if "nations" in name:
        folder, first = ("womensinternationals", 1900) if "women" in name else ("internationals", 1991)
        return _query(f"""select date::varchar, substr(date::varchar, 1, 4), home_team, away_team, home_score, away_score
                          from read_csv('{ROOT / folder / "results.csv"}', nullstr = 'NA')
                          where home_score is not null and away_score is not null and date::varchar between '{first}' and '2026'""")
    if name.startswith("football, "):
        return _query(f"""select Date::varchar, Season, home, visitor, hgoal, vgoal from read_csv('{ROOT / "engsoccerdata" / name[10:].lower()}.csv',
                          nullstr = 'NA', ignore_errors = true) where hgoal is not null and vgoal is not null and Date is not null""")
    if name.startswith("college field hockey"):
        out, seen = [], set()
        for p in sorted((ROOT / "octonion/field_hockey").glob("csv_ncaa_games_*.csv")):
            with p.open(encoding="utf8", errors="replace") as f:
                for r in csv.DictReader(f):
                    if not re.fullmatch(r"\d\d/\d\d/\d{4}", r["game_date"]) or not (r["team_score"].isdigit() and r["opponent_score"].isdigit()):
                        continue
                    m, d, y = r["game_date"].split("/")
                    us, them, x, z = r["team_id"], r["opponent_id"], float(r["team_score"]), float(r["opponent_score"])
                    if not them or us == them or int(r["year"]) < 2010 or (key := (r["game_date"], *sorted((us, them)))) in seen:
                        continue
                    seen.add(key)
                    away = r["location"].startswith("Away")
                    out.append((_day(f"{y}-{m}-{d}"), r["year"], *((them, us, z, x) if away else (us, them, x, z)), None))
        return out
    if name.startswith("rugby"):
        from .further import ALIKE

        out = []
        for p in sorted((ROOT / "rugby").glob("*.json")):
            k, year = re.fullmatch(r"(.*?)-(\d{4}).*", p.stem).groups()
            if k in ("premiership", "celtic", "top14", "pro-d2"):
                body = json.loads(p.read_text())
                for r in body if isinstance(body, list) else [{c: body[c].get(i) for c in body} for i in body["home"]]:
                    (h, x), (a, y) = ((r[s].get("team"), r[s].get("score")) for s in ("home", "away"))
                    if h and a and "TBC" not in (h, a) and None not in (x, y) and isinstance(r.get("date"), str) and x + y > 0:
                        out.append((_day(r["date"]), year, ALIKE.get(h, h), ALIKE.get(a, a), float(x), float(y), None))
        return out
    if name.startswith("handball"):
        out = []
        for p in sorted((ROOT / "openligadb").glob("[hH][bB][lL]*.json")):
            for m in json.loads(p.read_text()):
                end = [r for r in m["matchResults"] if r["resultName"] == "Endergebnis"]
                if m["matchIsFinished"] and end and None not in (x := (end[0]["pointsTeam1"], end[0]["pointsTeam2"])) and sum(x):
                    out.append((_day(m["matchDateTime"]), str(m["leagueSeason"]), m["team1"]["teamName"].strip(), m["team2"]["teamName"].strip(), *map(float, x), None))
        return out
    held = {}  # College baseball: every inning of each side.
    for p in sorted((ROOT / "collegebaseball").glob("*.csv.gz")):
        with gzip.open(p, "rt", encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                if re.fullmatch(r"\d\d/\d\d/\d{4}", (r["game_date"] or "")[:10]) and r["runs_total"].isdigit() and int(r["season"]) <= 2024:
                    held.setdefault((r["contest_id"], r["game_date"][:10], r["season"]), {})[r["home_away"]] = r["team"], float(r["runs_total"])
    return [(_day(f"{d[6:]}-{d[:2]}-{d[3:5]}"), s, g["home"][0], g["away"][0], g["home"][1], g["away"][1], None)
            for (_, d, s), g in held.items() if len(g) == 2 and "home" in g and "away" in g]


@lru_cache(4)
def games(name):
    some = sorted({r for r in _raw(name) if r[2] != r[3]}, key=lambda r: r[:6])
    usual = float(np.median([r[4] + r[5] for r in some]))
    out = []
    for i, (at, season, h, a, x, y, line) in enumerate(some):
        c = Contest(f"{i:07}", at, season, {f"team:{h}": 1.0}, {f"team:{a}": 1.0})
        # A line far from any total is one typed wrong.
        out.append(Scored(Played(c, x - y, at + DAY / 2), x + y, line if line and 0.6 * usual < line < 1.6 * usual else None))
    return out


def jobs():
    out, rng = [], np.random.default_rng(659)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 300:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def _after(past, rest, late):
    """Every game of ``rest`` forecast from all that was out by then."""
    found = fit(past)
    model, i, out = found.model(), 0, []
    done = sorted((*late, *rest), key=lambda g: (g.game.ready, g.game.contest.event))
    for g in rest:
        while i < len(done) and done[i].game.ready <= g.game.contest.at:
            model.learn(done[i])
            i += 1
        out.append(model.forecast(g.game.contest).total)
    return out


def one(job):
    """Each game's loss over three totals, its squared error and its CRPS, every way."""
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = games(name)[at:at + size + after]
    start = some[size].game.contest.at
    past, rest = [g for g in some[:size] if g.game.ready <= start], some[size:]
    late = [g for g in some[:size] if g.game.ready > start]
    if len(past) < size / 2:
        return None
    totals = np.array([g.total for g in past])
    usual, wide = float(totals.mean()), float(totals.std())
    bell = tuple(float(scores._phi(x)) for x in scores.GRID)
    plain = lambda mean, spread, shape=bell: Total("", mean, spread, spread, 0.0, 0.0, {}, shape)  # noqa: E731
    bare = lambda x: [g._replace(line=None) for g in x]  # noqa: E731
    ways = {"found": _after(bare(past), bare(rest), bare(late))}
    count, total, i, before, average, old = len(past), float(totals.sum()), 0, Totals(usual, wide), [], []
    asked = lambda g: dict(event=g.game.contest.event, at=g.game.contest.at, season=g.game.contest.season,  # noqa: E731
                           home=next(iter(g.game.contest.home))[5:], away=next(iter(g.game.contest.away))[5:])
    for g in past:
        before.learn(**asked(g), total=g.total)
    done = sorted((*late, *rest), key=lambda g: (g.game.ready, g.game.contest.event))
    for g in rest:
        while i < len(done) and done[i].game.ready <= g.game.contest.at:
            before.learn(**asked(done[i]), total=done[i].total)
            count, total, i = count + 1, total + done[i].total, i + 1
        average.append(plain(total / count, wide))
        t = before.forecast(**asked(g))
        old.append(plain(t.mean, t.spread))
    ways |= {"average": average, "before": old}
    if name in MARKET:
        ways["lined"] = _after(past, rest, late)
        off = np.array([g.total - g.line for g in past if g.line is not None])
        shape = scores._shape((off - off.mean()) / off.std())
        ways["close"] = [plain(g.line + off.mean(), float(off.std()), shape) if g.line is not None else None for g in rest]
    bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in (0.3, 0.5, 0.7)]

    def lost(t, came):
        if t is None:
            return (np.nan,) * 3
        chance = np.clip([t.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if came > b else 1 - p) for p, b in zip(chance, bars, strict=True)]), (came - t.mean) ** 2 / wide**2, t.crps(came) / wide

    out = {k: np.array([lost(t, g.total) for t, g in zip(v, rest, strict=True)]) for k, v in ways.items()}
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}

    def beside(title, new, old, names, measure=0):
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            rows, by = [], {}
            for job, out, week in got:
                if job[0] in names:
                    a, b = out[new][:, measure], out[old][:, measure]
                    has = np.isfinite(a) & np.isfinite(b)
                    rows.append((job, [b[has], a[has]], [w for w, h in zip(week, has, strict=True) if h]))
            for k in names:
                if any(r[0][0] == k and r[0][1] in sizes for r in rows):
                    by[k] = resampled([r for r in rows if r[0][0] == k], 1, 0, sizes, seed=659)
            body[f"{title}, {sized}"] = {k: told(*v) for k, v in by.items()} | {
                "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}

    beside("found beside the average", "found", "average", NAMES)
    beside("found beside what was there before", "found", "before", NAMES)
    beside("crps, found beside what was there before", "found", "before", NAMES, 2)
    beside("past closing totals beside none", "lined", "found", MARKET)
    beside("found beside the closing total", "found", "close", MARKET)
    beside("with past closing totals beside the closing total", "lined", "close", MARKET)
    share = {}
    for k in NAMES:
        for s in SIZES:
            some = [r[1] for r in got if r[0][:2] == (k, s)]
            if some:
                has = [np.isfinite(o["close"][:, 1]) if "close" in o else np.ones(len(o["found"]), bool) for o in some]
                flat = np.concatenate([o["average"][h, 1] for o, h in zip(some, has, strict=True)]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][h, 1] for o, h in zip(some, has, strict=True)]).mean() / flat)
                                                   for w in WAYS[1:] if w in some[0]}
    body["share of squared error taken off the average"] = share
    body["loss"] = {k: {w: float(np.nanmean(np.concatenate([r[1][w][:, 0] for r in got if r[0][0] == k]))) for w in WAYS
                        if any(w in r[1] for r in got if r[0][0] == k)} for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(usual=list(scores.USUAL), stray=list(scores.STRAY), uneven=scores.UNEVEN, smooth=scores.SMOOTH, normal=scores.NORMAL, shy=scores.SHY,
                rounds=scores.ROUNDS, warm=scores.WARM, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            print(f"{k:42}{len(some):7}  {some[0].game.contest.season} to {some[-1].game.contest.season}  sides",
                  f"{len({next(iter(g.game.contest.home)) for g in some}):4}  usual {np.mean([g.total for g in some]):6.1f}  lines {sum(g.line is not None for g in some):6}",
                  dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        from .ground import show

        if RESULT.exists():
            raise SystemExit("already scored for W659")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W659 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W659 count is not reproduced")
