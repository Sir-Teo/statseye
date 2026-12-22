"""W635: a side is known by all its games, and each competition keeps its own ways.

    python -m research.climb.joined counts    # games and sides, and nothing of who won
    python -m research.climb.joined freeze
    python -m research.climb.joined score     # once
    python -m research.climb.joined verify
"""

import csv
import io
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye.adapt import fit, replay, surprise

from . import strangers
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told
from .whole import EDGE, Told, found, placed

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen33.json", HERE / "results37.json"
SIZES = (100, 200, 400, 1000, 2500)
LARGEST = 60_000  # Games in a pool, for time.
SPORTS = {
    "FA Cup, 1888 to 2012": ("facup",),
    "English League Cup, 1960 to 2012": ("leaguecup",),
    "European Cup, 1955 to 2012": ("champs",),
    "English league, four divisions, 1888 to 2012": ("tier 1", "tier 2", "tier 3", "tier 4"),
    "men's cricket between nations, three forms": ("t20s", "odis", "tests"),
    "women's cricket between nations, two forms": ("t20s women", "odis women"),
    "county cricket, two forms": ("ntb", "cch"),
    "women's college volleyball, three levels": ("div1", "div2", "div3"),
}
ALIKE = {
    "Nantes": "FC Nantes", "Metz": "FC Metz", "Toulouse": "Toulouse FC", "Internazionale": "Inter",
    "Bologna": "Bologna FC", "Torino": "Torino FC", "Parma AC": "Parma", "Parma FC": "Parma", "Lazio": "Lazio Roma",
    "Udinese": "Udinese Calcio", "AC Chievo Verona": "Chievo Verona", "Twente": "FC Twente", "Sevilla": "Sevilla FC",
    "Barcelona": "FC Barcelona", "Villarreal": "Villarreal CF", "Osasuna": "CA Osasuna",
    "Saarbrucken": "1. FC Saarbrucken", "Schalke 04": "FC Schalke 04", "Nurnberg": "1. FC Nurnberg",
    "Koln": "1. FC Koln", "Bayern Munich": "Bayern Munchen", "Borussia Monchengladbach": "Bor. Monchengladbach",
    "Kaiserslautern": "1. FC Kaiserslautern", "Hibernian FC": "Hibernian", "Heart of Midlothian": "Hearts",
    "Abderden": "Aberdeen", "Sporting CP": "Sp Lisbon", "FC Porto": "Porto", "SL Benfica": "Benfica",
    "Vitoria Guimaraes": "Guimaraes", "Sporting Braga": "Sp Braga", "Pacos de Ferreira": "Pacos Ferreira",
    "Ranger's": "Rangers", "Macclesfield Town": "Macclesfield", "Chester City": "Chester", "Barrow AFC": "Barrow",
    "Workington Town": "Workington", "Dagenham & Redbridge": "Dagenham and Redbridge",
    "Cheltenham Town": "Cheltenham", "Yeovil Town": "Yeovil", "Rushden and Diamonds": "Rushden & Diamonds",
    "Brighton and Hove Albion": "Brighton & Hove Albion", "Aldershot Town": "Aldershot",
    "Birmingham Bears": "Warwickshire",
}
COUNTRIES = {"England": "engsoccerdata2/england", "France": "engsoccerdata/france", "Italy": "engsoccerdata/italy",
             "Holland": "engsoccerdata/holland", "Spain": "engsoccerdata2/spain", "Germany": "engsoccerdata2/germany",
             "Scotland": "engsoccerdata/scotland", "Portugal": "engsoccerdata/portugal"}


def _score(name, path, r):
    if not (r["hgoal"].isdigit() and r["vgoal"].isdigit()) or r["Date"] in ("NA", "") or "NA" in (r["home"], r["visitor"]):
        return None
    if r.get("nonmatch", "NA") not in ("NA", "") or not 1888 <= int(r["Season"]) <= 2011:
        return None
    h, a = (ALIKE.get(r[k], r[k]) for k in ("home", "visitor"))
    neutral = r.get("neutral", "NA").lower() in ("yes", "y", "true", "1")
    return _game(name, _day(r["Date"]), r["Season"], h, a, neutral, int(r["hgoal"]) - int(r["vgoal"]))


def _nations(path):
    """As in W624 and W625: nobody is put at home, and a game of days is out when it ends."""
    out = []
    with zipfile.ZipFile(ROOT / f"{path}_csv2.zip") as z:
        for name in sorted(z.namelist()):
            if not name.endswith("_info.csv"):
                continue
            seen, teams, days = {}, [], []
            for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                if r[:2] == ["info", "team"]:
                    teams.append(ALIKE.get(r[2], r[2]))
                elif r[:2] == ["info", "date"]:
                    days.append(_day(r[2]))
                elif r[0] == "info" and len(r) == 3:
                    seen.setdefault(r[1], r[2])
            won = seen.get("winner") or seen.get("eliminator")
            won = ALIKE.get(won, won)
            level = any(x in path for x in ("tests", "cch", "pks")) and seen.get("outcome") in ("draw", "tie")
            if len(teams) == 2 and (level or won in teams):
                teams.sort()
                g = _game(f"{path} {name.split('_')[0]}", min(days), seen["season"], *teams, True,
                          0 if level else 1 if won == teams[0] else -1)
                out.append(g._replace(ready=max(days) + 80000))
    return out


@lru_cache(2)
def pool(sport):
    """Every game, in which competitions each counts, and the league a side is in that season."""
    out, of, member = [], {}, {}
    if "volleyball" in sport:
        for d in ("div1", "div2", "div3"):
            for g in strangers.games(d):
                if g.contest.event not in of:
                    out.append(g)
                of.setdefault(g.contest.event, []).append(d)
            for path in sorted((ROOT / "volleyball").glob(f"*_{d}_*.csv")):
                for r in strangers._csv(path.relative_to(ROOT)):
                    member["team:" + r["Team"].strip(), r["Season"][:4]] = d
        return _tidy(out), of, member
    if "cricket" in sport:
        some = {"men's cricket between nations, three forms": dict(t20s="cricket/t20s_male", odis="cricket/odis_male", tests="multiday/tests_male"),
                "women's cricket between nations, two forms": {"t20s women": "cricket/t20s_female", "odis women": "othercricket/odis_female"},
                "county cricket, two forms": dict(ntb="cricket/ntb_male", cch="multiday/cch_male")}[sport]
        for k, path in some.items():
            for g in _nations(path):
                out.append(g)
                of[g.contest.event] = [k]
        return _tidy(out), of, member
    files = {"facup": "engsoccerdata/facup", "leaguecup": "engsoccerdata/leaguecup", "England": COUNTRIES["England"]}
    if "European" in sport:
        files = {"champs": "engsoccerdata/champs", **COUNTRIES}
    for k, path in files.items():
        with open(ROOT / f"{path}.csv", encoding="utf-8-sig", errors="replace") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if "European" in sport and k in COUNTRIES and r["tier"] != "1":
                    continue  # First divisions only: these are the clubs that get there.
                if g := _score(f"{k} {i}", path, r):
                    league = k in COUNTRIES
                    name = f"tier {r['tier']}" if k == "England" and "European" not in sport else k
                    out.append(g)
                    of[g.contest.event] = [name]
                    if league:
                        for t in (*g.contest.home, *g.contest.away):
                            # A cup may hold clubs of every level, a land in Europe is one place.
                            member[t, g.contest.season] = name
    return _tidy(out), of, member


def jobs():
    out = []
    for sport, some in SPORTS.items():
        games, of, _ = pool(sport)
        for k in some:
            at = [i for i, g in enumerate(games) if k in of[g.contest.event]]
            n = len(at)
            for size in SIZES:
                after = min(1000, max(400, size))
                room = n - size - after
                if room >= 0:
                    many = min(3, 1 + room // after)
                    starts = [int(room * i / max(1, many - 1)) for i in range(many)]
                    out += [(sport, size, x, after, k) for x in starts if at[x + size + after - 1] - at[x] < LARGEST]
    return out


def sided(games, of, member):
    """Each side with its league of that season, and each competition with a home edge of its own."""
    out = []
    for g in games:
        c = g.contest
        if member:
            h, a = ("place:" + member.get((next(iter(x)), c.season), "none") for x in (c.home, c.away))
            if h != a:
                c = replace(c, home={**c.home, h: 1.0}, away={**c.away, a: 1.0})
        if not c.neutral:
            c = replace(c, factors={"home in " + of[c.event][0]: 1.0})
        out.append(g._replace(contest=c))
    return out


def told_of(games, keep, s, same, apart):
    """The loss of each game kept, in order. ``same`` are of the competition asked about."""
    model, first, out = Told(s), 0, []
    other = replace(s, noise=s.noise * apart)
    done = sorted(range(len(games)), key=lambda i: (games[i].ready, games[i].contest.event))
    for i, g in enumerate(games):
        if keep[i]:
            while first < len(done) and games[done[first]].ready <= g.contest.at:
                j = done[first]
                model.ending, model.settings = same[j], s if same[j] else other
                model.learn(games[j].contest, games[j].margin)
                first += 1
            model.settings = s
            out.append(surprise(g, model.forecast(g.contest)))
    return np.array(out)


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    began = time.time()
    sport, size, start, after, k = job
    games, of, member = pool(sport)
    at = [i for i, g in enumerate(games) if k in of[g.contest.event]][start:start + size + after]
    # The pool begins where the window does, so that no way sees further back than another.
    games = games[at[0]:at[-1] + 1]
    same = [k in of[g.contest.event] for g in games]
    cut = at[size] - at[0]
    while games[cut - 1].contest.at == games[cut].contest.at:
        cut -= 1  # A day is not split between what is learned from and what is asked.
    own = [g for g, x in zip(games, same, strict=True) if x]
    n = sum(same[:cut])
    s = fit(own[:n]).settings
    old = np.array([surprise(g, f) for g, f in replay(own, s)[0]])
    both = sided(games, of, member)
    x = found(games[:cut], same[:cut])
    x = replace(x, factors={f: EDGE for g in both for f in g.contest.factors})
    new, apart = placed(both[:cut], same[:cut], x, soft=True)
    late = max(own[int(0.2 * n)].contest.at, games[int(0.2 * cut)].contest.at)
    was = [x and g.contest.at > late for g, x in zip(games[:cut], same, strict=False)]
    before = (float(sum(old[i] for i in range(n) if own[i].contest.at > late)),
              float(told_of(both[:cut], was, new, same, apart).sum()))
    got = told_of(both, [x and i >= cut for i, x in enumerate(same)], new, same, apart)
    pick = got if before[1] < before[0] else old[n:]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in own[n:]]
    return job, [old[n:], pick, got], week, dict(used=before[1] < before[0], before=before, apart=apart, pool=cut, seconds=time.time() - began)


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: (-j[1], j[0]))))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, new, sizes in (("all", 1, SIZES), ("under 1000", 1, SIZES[:3]), ("1000 and more", 1, SIZES[3:]),
                             ("without the choice", 2, SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, 0, sizes, seed=635) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["used"] = {k: float(np.mean([r[3]["used"] for r in got if r[0][0] == k])) for k in SPORTS}
    body["noisier"] = {k: float(np.median([r[3]["apart"] for r in got if r[0][0] == k])) for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    body["by competition"] = {c: float(np.mean([np.mean([(r[1][1] - r[1][0]).mean() for r in got if (r[0][4], r[0][1]) == (c, z)])
                                                for z in SIZES if any((r[0][4], r[0][1]) == (c, z) for r in got)]))
                              for some in SPORTS.values() for c in some}
    return body, sum(r[3]["seconds"] for r in got)


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        for sport, some in SPORTS.items():
            games, of, member = pool(sport)
            print(sport, len(games), "sides", len({t for g in games for t in (*g.contest.home, *g.contest.away)}),
                  "places", sorted(set(member.values())))
            for k in some:
                js = [j for j in jobs() if j[4] == k]
                print("  ", k, sum(k in of[g.contest.event] for g in games), [j[1] for j in js])
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(edge=EDGE, largest=LARGEST, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W635")
        assert json.loads(FROZEN.read_text()) == dict(edge=EDGE, largest=LARGEST, windows=[list(j) for j in jobs()])
        body, took = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name)
            for k, v in r.items():
                print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]])
                      if isinstance(v, dict) and "delta" in v else v)
        print("seconds of work", took)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W635 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W635 count is not reproduced")
