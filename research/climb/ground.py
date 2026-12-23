"""W656: a side may be better or worse under one condition than under another. See plan54.md.

    python -m research.climb.ground counts
    python -m research.climb.ground freeze
    python -m research.climb.ground score     # once
    python -m research.climb.ground verify
"""

import csv
import io
import json
import os
import sys
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import closing, relined
from .newcomers import ROOT, _cricket, _day, _game
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen54.json", HERE / "results60.json"
SIZES = (100, 400, 1000, 2500, 5000)
ASIA = {"India", "Pakistan", "Sri Lanka", "Bangladesh", "Afghanistan", "United Arab Emirates", "Nepal", "Oman", "Hong Kong"}
MATTERS = ("tennis, men, 2011 to 2024", "tennis, women, 2007 to 2024", "tennis, men, 2011 to 2024, with lines",
           "tennis, women, 2007 to 2024, with lines", "cricket, women's nations, in Asia or not", "cricket, Tests, in Asia or not")
LITTLE = ("NFL, 2014 to 2026, roof or none", "football nations, 2010 on, friendly or not", "MLB, 2017 to 2021, day or night")


def _tennis(tour, since):
    ground = {}
    with (ROOT / f"odds/{tour}.csv").open(encoding="utf8") as rows:
        for r in csv.DictReader(rows):
            if r["Date"][:1] in "12":
                ground[f"{int(_day(r['Date']))}-{r['Player_1']}-{r['Player_2']}"] = r["Surface"]
    return [_on(g, ground[g.contest.event]) for g in relined.tennis(tour) if g.contest.at >= _day(since)]


def _on(g, what):
    return g._replace(contest=replace(g.contest, on=(what,)))


def _asia(which):
    """Matches between nations, and whether the ground is of a land in Asia. A town is of the side that played there most."""
    where, who = {}, defaultdict(Counter)
    with zipfile.ZipFile(ROOT / f"{which}_csv2.zip") as z:
        for name in z.namelist():
            if name.endswith("_info.csv"):
                rows = [r for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))) if len(r) > 2]
                town = next((r[2] for r in rows if r[1] == "city"), None) or next((r[2] for r in rows if r[1] == "venue"), "")
                where[name.split("_")[0]] = town
                who[town].update(r[2] for r in rows if r[1] == "team")
    land = {town: sides.most_common(1)[0][0] for town, sides in who.items()}
    return [_on(g, "Asia" if land[where[g.contest.event]] in ASIA else "elsewhere") for g in _cricket("../" + which)]


@lru_cache(3)
def games(name):
    if name.startswith("tennis"):
        some = _tennis("wta", "2007-01-01") if "women" in name else _tennis("atp", "2011-01-01")
        some = some if "lines" in name else [g._replace(line=None) for g in some]
    elif name.startswith("cricket"):
        some = _asia("cricket/t20s_female" if "women" in name else "multiday/tests_male")
    elif name.startswith("NFL"):
        with (ROOT.parent / "nfl.csv").open() as f:
            some = [_on(_game(r["game_id"], _day(r["gameday"]), r["season"], r["home_team"], r["away_team"], r["location"] == "Neutral",
                              int(r["home_score"]) - int(r["away_score"])), "in" if r["roof"] in ("dome", "closed") else "out")
                    for r in csv.DictReader(f) if r["home_score"] and int(r["season"]) >= 2014]
    elif name.startswith("football"):
        with (ROOT / "internationals/results.csv").open(encoding="utf8") as f:
            some = [_on(_game(i, _day(r["date"]), r["date"][:4], r["home_team"], r["away_team"], r["neutral"] == "TRUE",
                              int(r["home_score"]) - int(r["away_score"])), "friendly" if r["tournament"] == "Friendly" else "not")
                    for i, r in enumerate(csv.DictReader(f)) if r["date"] >= "2010" and r["home_score"].isdigit() and r["away_score"].isdigit()]
    else:
        with zipfile.ZipFile(ROOT / "retrosheet/gameinfo.zip") as z:
            when = {r["gid"]: r["daynight"] for r in csv.DictReader(io.TextIOWrapper(z.open("gameinfo.csv"), errors="replace")) if r["season"] >= "2017"}
        some = [_on(g._replace(did=None, contest=replace(g.contest, people=((), ()))), when.get(g.contest.event, "night"))
                for g in closing.games("MLB")[0] if "2017" <= g.contest.season <= "2021"]
    return sorted(some, key=lambda g: (g.contest.at, g.contest.event))


def jobs():
    out, rng = [], np.random.default_rng(656)
    for name in (*MATTERS, *LITTLE):
        n = len(games(name))
        for size in SIZES:
            after = min(1000, n - size)
            if after >= 300:
                room = n - size - after
                many = min(8, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = games(name)[at:at + size + after]
    past = [g for g in some[:size] if g.ready <= some[size].contest.at]
    if len(past) < size / 2:
        return None
    bare = [g._replace(contest=replace(g.contest, on=())) for g in past]
    lost, share = [], 0.0
    for known in (bare, past):
        s = fit(known, home=not name.startswith(("tennis", "cricket"))).settings
        lost.append(np.array([surprise(g, f) for g, f in replay(some, s)[0][size:]]))
        if "on" in s.kinds:
            share = s.kinds["on"].sd / (s.kinds["on"].sd ** 2 + s.kinds["team"].sd ** 2) ** 0.5
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, lost, week, share


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: r[0])
    body = {}
    for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=656) for k in (*MATTERS, *LITTLE)
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()}
        for what, some in (("mean where it matters", MATTERS), ("mean where it hardly does", LITTLE)):
            if both := [by[k] for k in some if k in by]:
                body[name][what] = told(np.mean([v[0] for v in both]), np.mean([v[1] for v in both], axis=0))
    names = (*MATTERS, *LITTLE)
    body["loss without and with"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1)] for k in names}
    body["mean share"] = {k: {str(s): float(np.mean([r[3] for r in got if r[0][:2] == (k, s)])) for s in SIZES if any(r[0][:2] == (k, s) for r in got)} for k in names}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def show(body):
    for k, v in body.items():
        print(k)
        for a, b in v.items():
            print(f"   {a:44}", f"{b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]" if isinstance(b, dict) and "delta" in b else b)


def settings():
    return dict(under=adapt.UNDER, shares=list(adapt.SHARES), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in (*MATTERS, *LITTLE):
            some = games(k)
            print(f"{k:44}", len(some), Counter(g.contest.on[0] for g in some).most_common(5), {s: sum(j[:2] == (k, s) for j in jobs()) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W656")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W656 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W656 count is not reproduced")
