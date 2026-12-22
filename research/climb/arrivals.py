"""W628: how strong a newcomer is, found from those that came, on histories not used before."""

import csv
import gzip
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

import numpy as np

from statseye.adapt import _search, fit, replay, surprise

from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen31.json", HERE / "results33.json"
PULL = 2.0
SIZES = (100, 200, 400, 1000, 2500, 6000)
MOST = 1500
EUROPE = ("CL", "CLQ", "EL", "ELQ", "UCOL", "ECLQ")
SPORTS = {
    "clubs in European cups": ("europe",),
    "seven first divisions": ("BRA1", "DK1", "MLS1", "PL1", "RU1", "SA1", "UKR1"),
    "ten national cups": ("CDR", "CIT", "DFB", "DKP", "FAC", "GRP", "NLP", "RUP", "SFA", "UKRP"),
    "Indian state T20 cricket": ("sma_male",),
}
CRICKET = SPORTS["Indian state T20 cricket"]


def placed(games, s, warm=0.2):
    """The settings with the likeliest strength of a side that turns up after the first season."""
    skip, k = int(warm * len(games)), s.kinds["team"]

    def count(at):
        x = replace(s, kinds={**s.kinds, "team": replace(k, new=k.sd * PULL * at[0])})
        return sum(surprise(g, f) for g, f in replay(games, x)[0][skip:]) + at[0] ** 2 / 2, x

    return _search(count, [1.0], 0.1, 12)[1][1]


def plain(games, home):
    s = fit(games, home=home).settings
    return replace(s, kinds={"team": replace(s.kinds["team"], new=0.0, meet=0.0)})


@lru_cache(3)
def games(which):
    out = []
    if which in CRICKET:
        with zipfile.ZipFile(ROOT / f"morecricket/{which}_csv2.zip") as z:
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
                    teams.sort()
                    out.append(_game(name.split("_")[0], _day(seen["date"]), seen["season"], *teams, True,
                                     1 if won == teams[0] else -1))
        return _tidy(out)
    some = EUROPE if which == "europe" else (which,)
    with gzip.open(ROOT / "transfermarkt/games.csv.gz", "rt", encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["competition_id"] in some and all(r[k].split(".")[0].isdigit() for k in (
                    "home_club_id", "away_club_id", "home_club_goals", "away_club_goals")):
                # Each competition's own round names say nothing here. A neutral ground is not told.
                out.append(_game(r["game_id"], _day(r["date"][:10]), r["season"], r["home_club_id"], r["away_club_id"],
                                 False, int(float(r["home_club_goals"])) - int(float(r["away_club_goals"]))))
    return _tidy(out)


def jobs():
    out = []
    for sport, some in SPORTS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(MOST, max(200 if k in CRICKET else 400, size))
                room = n - size - after
                if room >= 0:
                    many = min(4, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, which = job
    part = games(which)[at:at + size + after]
    old = plain(part[:size], which not in CRICKET)
    new = placed(part[:size], old)
    lost = [np.array([surprise(g, f) for g, f in replay(part, x)[0][size:]]) for x in (old, new)]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, new.kinds["team"].new / new.kinds["team"].sd


def measure():
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=628) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: {str(z): [float(np.concatenate([r[1][i] for r in got if r[0][:2] == (k, z)]).mean())
                                 for i in (0, 1)] for z in SIZES if any(r[0][:2] == (k, z) for r in got)}
                    for k in SPORTS}
    body["a newcomer, in spreads of the field"] = {k: float(np.mean([r[3] for r in got if r[0][0] == k])) for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for sport, some in SPORTS.items():
            print(sport)
            for k in some:
                g = games(k)
                day = [datetime.fromtimestamp(x.contest.at, UTC).date().isoformat() for x in (g[0], g[-1])]
                print("  ", k, len(g), *day, "sides", len({t for x in g for t in (*x.contest.home, *x.contest.away)}),
                      dict(Counter(j[1] for j in jobs() if j[4] == k)))
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(pull=PULL, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W628")
        assert json.loads(FROZEN.read_text()) == dict(pull=PULL, windows=[list(j) for j in jobs()])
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
        print("largest difference from the W628 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W628 count is not reproduced")
