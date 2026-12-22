"""W639: one side under two names.

    python -m research.climb.sides counts
    python -m research.climb.sides freeze
    python -m research.climb.sides score     # once
    python -m research.climb.sides verify

Two tests of ``statseye.check.doubts``. The archives of college football number each school, so it is
known which names are one school. And past games from one source are followed by a season from
another, where most clubs are spelled otherwise: every pair said to be one side is joined, with
nobody looking them over, and the season is forecast.
"""

import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import check
from statseye.adapt import fit, replay, surprise
from statseye.check import doubts, rename

from .newcomers import ROOT, _day, _game
from .relations import told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen37.json", HERE / "results41.json"
COLLEGES = {"men's football": "soccer-m", "women's football": "soccer-w", "field hockey": "field_hockey", "ice hockey": "hockey"}
LANDS = {"England": ("engsoccerdata2/england", "en"), "Germany": ("engsoccerdata2/germany", "de"),
         "Spain": ("engsoccerdata2/spain", "es"), "Italy": ("engsoccerdata/italy", "it"), "France": ("engsoccerdata/france", "fr"),
         "Holland": ("engsoccerdata/holland", "nl"), "Portugal": ("engsoccerdata/portugal", "pt")}
YEARS, PAST = ("2012-13", "2014-15", "2017-18", "2020-21", "2023-24"), 2000


def college(sport):
    """Every game once, under the names one of the two sides told it by, and the number of each name."""
    held, number = {}, defaultdict(Counter)
    for path in sorted((ROOT / "octonion" / sport).glob("*ncaa_games_*.csv")):
        with path.open(encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                us, them = r["team_id"], r["opponent_id"]
                if not (us.isdigit() and them.isdigit()) or us == them or not re.fullmatch(r"\d\d/\d\d/\d{4}", r["game_date"]):
                    continue
                m, d, y = r["game_date"].split("/")
                if int(y) != int(r["year"]) - (int(m) > 6) or not (r["team_score"].isdigit() and r["opponent_score"].isdigit()):
                    continue
                held.setdefault((f"{y}-{m}-{d}", *sorted((us, them))), (r["year"], r["team_name"], r["opponent_name"],
                                                                       int(r["team_score"]) - int(r["opponent_score"]), us, them))
    out = []
    for i, ((day, *_), (year, a, b, margin, us, them)) in enumerate(held.items()):
        out.append(_game(f"{i:07}", _day(day), year, a, b, True, margin))
        number["team:" + a][us] += 1
        number["team:" + b][them] += 1
    return out, {n: c.most_common(1)[0][0] for n, c in number.items()}


def named(sport):
    games, number = college(sport)
    said = [d.about for d in doubts(games) if d.what == "name"]
    by = defaultdict(list)
    for n, k in number.items():
        by[k].append(n)
    return dict(names=len(number), said=len(said), right=sum(number[a] == number[b] for a, b in said),
                # Joining n names of one school takes n - 1 pairs.
                there=sum(len(x) - 1 for x in by.values()))


@lru_cache(8)
def old(land):
    out = []
    with open(ROOT / f"{LANDS[land][0]}.csv", encoding="utf-8-sig", errors="replace") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if r["Date"] not in ("NA", "") and r["hgoal"].isdigit() and r["vgoal"].isdigit() and int(r["Season"]) >= 1995:
                out.append(_game(f"{i:07}", _day(r["Date"]), r["Season"], r["home"], r["visitor"], False, int(r["hgoal"]) - int(r["vgoal"])))
    return sorted(out, key=lambda g: (g.contest.at, g.contest.event))


def new(land, year):
    out = []
    for path in sorted((ROOT / "footballjson").glob(f"{year}.{LANDS[land][1]}.*.json")):
        for i, m in enumerate(json.loads(path.read_text())["matches"]):
            p = m["score"]["ft"] if isinstance(m["score"], dict) else m["score"]
            out.append(_game(f"{path.stem} {i:04}", _day(m["date"]), year[:4], m["team1"], m["team2"], False, p[0] - p[1]))
    return sorted(out, key=lambda g: (g.contest.at, g.contest.event))


def joins(land, year):
    late = new(land, year)
    past = [g for g in old(land) if int(g.contest.season) < int(year[:4]) and g.contest.at < late[0].contest.at][-PAST:]
    return past, late


def same(land, year, late):
    """The true names, as both sources hold that season: who had the same scores on the same days."""
    seen, votes = defaultdict(list), defaultdict(Counter)
    for g in old(land):
        if g.contest.season == year[:4]:
            seen[g.contest.at, g.margin].append(g.contest)
    for g in late:
        for c in seen[g.contest.at, g.margin]:
            for x, y in ((g.contest.home, c.home), (g.contest.away, c.away)):
                votes[next(iter(x))][next(iter(y))] += 1
    return {n: v.most_common(1)[0][0] for n, v in votes.items() if v.most_common(1)[0][0] != n}


def windows():
    return [(land, year) for land in LANDS for year in YEARS if (ROOT / f"footballjson/{year}.{LANDS[land][1]}.1.json").exists()]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    past, late = joins(*job)
    truth = same(*job, late)
    # The names and days of a season are known before it. Its scores are not used here.
    said = {d.about[1]: d.about[0] for d in doubts(past + late) if d.what == "name"}
    lost, model = [], fit(past).settings
    for names in ({}, said, truth):
        some = rename(past + late, names)
        found = fit(some[:len(past)]).settings if names else model
        told_ = {g.contest.event: surprise(g, f) for g, f in replay(some, found)[0]}
        lost.append(np.array([told_[g.contest.event] for g in late]))
    known = {t for g in past for t in (*g.contest.home, *g.contest.away)}
    sides = {t for g in late for t in (*g.contest.home, *g.contest.away)}
    want = {n: o for n, o in truth.items() if o in known}
    final = {n: next(iter(rename([late[0]._replace(contest=late[0].contest.__class__("x", 0.0, "0", {n: 1.0}, {"team:-": 1.0}))], said)[0].contest.home))
             for n in sides}
    back = {o: next(iter(rename([late[0]._replace(contest=late[0].contest.__class__("x", 0.0, "0", {o: 1.0}, {"team:-": 1.0}))], said)[0].contest.home))
            for o in want.values()}
    right = sum(final[n] == back[o] for n, o in want.items())
    wrong = sum(final[n] != n and (n not in want or final[n] != back[want[n]]) for n in sides)
    week = [int((g.contest.at / 86400 + 3) // 7) for g in late]
    return job, lost, week, dict(sides=len(sides), spelled_otherwise=len(want), joined_right=right, joined_wrong=wrong)


def resampled(some, a, b, draws=4000, seed=639):
    """The mean change over seasons, and with whole weeks resampled in each."""
    rng, point, spread = np.random.default_rng(seed), [], []
    for _, lost, week, _ in some:
        d, (_, at) = lost[a] - lost[b], np.unique(week, return_inverse=True)
        n, s = np.bincount(at).astype(float), np.bincount(at, d)
        pick = rng.multinomial(len(n), np.full(len(n), 1 / len(n)), size=draws)
        point.append(d.mean())
        spread.append(pick @ s / (pick @ n))
    return np.mean(point), np.mean(spread, axis=0)


def measure():
    with ProcessPoolExecutor(17) as ran:
        names, got = ran.map(named, COLLEGES.values()), ran.map(one, windows())
        body, got = {"names": dict(zip(COLLEGES, names, strict=True))}, list(got)
    for name, a, b in (("joined, less as it came", 1, 0), ("true names, less as it came", 2, 0), ("joined, less true names", 1, 2)):
        by = {k: resampled([r for r in got if r[0][0] == k], a, b) for k in LANDS}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["sides"] = {k: {x: sum(r[3][x] for r in got if r[0][0] == k) for x in got[0][3]} for k in LANDS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in LANDS}
    return body


def settings():
    return dict(bar=check.BAR, apart=check.APART, long=check.LONG, windows=[list(w) for w in windows()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        for k in COLLEGES.values():
            games, number = college(k)
            print(k, len(games), "games", len(number), "names", len(set(number.values())), "schools")
        for w in windows():
            past, late = joins(*w)
            known, sides = ({t for g in x for t in (*g.contest.home, *g.contest.away)} for x in (past, late))
            print(*w, len(past), len(late), "sides", len(sides), "spelled alike", len(sides & known), "true names found", len(same(*w, late)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W639")
        assert json.loads(FROZEN.read_text()) == settings()
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name)
            for k, v in r.items():
                print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]]) if isinstance(v, dict) and "delta" in v else v)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W639 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W639 count is not reproduced")
