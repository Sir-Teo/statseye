"""W633: a side never seen starts nearer the level of the one it is about to meet.

    python -m research.climb.strangers counts    # games and sides, and nothing of who won
    python -m research.climb.strangers freeze
    python -m research.climb.strangers score     # once
    python -m research.climb.strangers verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye.adapt import NEWCOMER, _search, fit, replay, surprise

from . import arrivals
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen32.json", HERE / "results36.json"
MEET = 0.5
ALIKE = {"Ranger's": "Rangers", "Brighton and Hove Albion": "Brighton & Hove Albion"}
SIZES, MOST = (100, 200, 400, 1000, 2500, 6000), 1500
SPORTS = {
    "FA Cup, 1871 to 2012": ("facup",),
    "European Cup, 1955 to 2012": ("champs",),
    "English League Cup, 1960 to 2012": ("leaguecup",),
    "English non-league football, nine divisions": ("I", "N", "S", "I.N", "I.S", "N.N", "N.S", "S.C", "S.SW"),
    "three first divisions to 1992": ("france", "holland", "italy"),
    "women's college volleyball, three levels": ("div1", "div2", "div3"),
}


def placed(games, s, warm=0.2):
    """How strong a newcomer is, looked for together with how much of the other side's level it shares."""
    from statseye._rerun import plan

    skip, k, quick = int(warm * len(games)), s.kinds["team"], plan(games)

    def count(at):
        x = replace(s, kinds={"team": replace(k, new=k.sd * NEWCOMER * at[0], meet=MEET * at[1])})
        return quick.loss(x, skip) + sum(v * v for v in at) / 2, x

    return _search(count, [1.0, 0.5], 0.1, 12)[1][1]


def _csv(path):
    with open(ROOT / path, encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


@lru_cache(1)
def _teams():
    return {r["Team"].strip() for path in (ROOT / "volleyball").glob("*.csv") for r in _csv(path.relative_to(ROOT))}


def _named(text):
    """A side's own name, without the tournament that is written after it, or it would pass for a new side."""
    if text in _teams():
        return text
    words = text.split(" ")
    for n in range(len(words) - 1, 0, -1):
        if " ".join(words[:n]) in _teams() and not words[n].startswith("("):
            return " ".join(words[:n])
    return re.sub(r" 20\d\d.*", "", text)


@lru_cache(3)
def games(which):
    out = []
    if which.startswith("div"):
        met = defaultdict(lambda: defaultdict(list))
        for path in sorted((ROOT / "volleyball").glob(f"*_{which}_*.csv")):
            for r in _csv(path.relative_to(ROOT)):
                came = re.fullmatch(r"([WL]) (\d)-(\d)", r["Result"].strip())
                if not came:
                    continue
                text = r["Opponent"].strip()
                away = text.startswith("@")
                other, _, where = text.lstrip("@ ").partition(" @")
                other, us = _named(re.sub(r"^#\d+ ", "", other).strip()), r["Team"].strip()
                month, day, year = r["Date"].split("(")[0].split("/")
                sets = int(came[2]) - int(came[3])
                home = (other, us, -sets) if away else (us, other, sets)
                # A match without a host is told by both sides, each as if at home.
                if where and us > other:
                    home = other, us, -sets
                met[f"{year}-{month}-{day}", min(us, other), max(us, other)][us].append((r["Season"][:4], bool(where), *home))
        for (day, a, b), by in met.items():
            for i, (season, neutral, h, w, margin) in enumerate(max(by.values(), key=len)):
                out.append(_game(f"{day} {a} {b} {i}", _day(day), season, h, w, neutral, margin))
        return _tidy(out)
    league = which[0].isupper()
    last = 1991 if which in SPORTS["three first divisions to 1992"] else 9999 if league else 2011
    for i, r in enumerate(_csv(f"engsoccerdata/{'england_nonleague' if league else which}.csv")):
        if (league and r["division"] != which) or int(r["Season"]) > last or r.get("nonmatch", "NA") not in ("NA", ""):
            continue
        if r["Date"] in ("NA", "") or not (r["hgoal"].isdigit() and r["vgoal"].isdigit()):
            continue
        r |= {k: ALIKE.get(r[k], r[k]) for k in ("home", "visitor")}
        neutral = r.get("neutral", "NA").lower() in ("yes", "y", "true", "1")
        out.append(_game(i, _day(r["Date"]), r["Season"], r["home"], r["visitor"], neutral, int(r["hgoal"]) - int(r["vgoal"])))
    return _tidy(out)


def jobs():
    out = []
    for sport, some in SPORTS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(MOST, max(400, size))
                room = n - size - after
                if room >= 0:
                    many = min(4, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, which = job
    part = games(which)[at:at + size + after]
    plain = fit(part[:size]).settings
    plain = replace(plain, kinds={"team": replace(plain.kinds["team"], new=0.0, meet=0.0)})
    old, new = arrivals.placed(part[:size], plain), placed(part[:size], plain)
    lost = [np.array([surprise(g, f) for g, f in replay(part, x)[0][size:]]) for x in (old, new)]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, new.kinds["team"].meet


def measure():
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=633) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["shared"] = {k: float(np.mean([r[3] for r in got if r[0][0] == k])) for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        for sport, some in SPORTS.items():
            print(sport)
            for k in some:
                g = games(k)
                day = [datetime.fromtimestamp(x.contest.at, UTC).date().isoformat() for x in (g[0], g[-1])]
                print("  ", k, len(g), *day, "sides", len({t for x in g for t in (*x.contest.home, *x.contest.away)}),
                      "neutral", round(np.mean([x.contest.neutral for x in g]), 2), dict(Counter(j[1] for j in jobs() if j[4] == k)))
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(meet=MEET, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W633")
        assert json.loads(FROZEN.read_text()) == dict(meet=MEET, windows=[list(j) for j in jobs()])
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name)
            for k, v in r.items():
                print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]])
                      if isinstance(v, dict) and "delta" in v else v)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W633 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W633 count is not reproduced")
