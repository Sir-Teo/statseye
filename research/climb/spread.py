"""W627: how bold a forecast is, learned as results come where nothing ends level."""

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

from statseye.adapt import fit, replay, surprise

from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen30.json", HERE / "results32.json"
ENDS = (0.2, 0.2, 0.004, 0.004)
SIZES = (100, 200, 400, 1000, 2500, 6000)
MOST = 1500
SPORTS = {"baseball, 1895 to 1960": ("old baseball",), "college baseball": ("college baseball",),
          "women's one-day cricket": ("odis_female",),
          "T20 leagues": ("psl_male", "cpl_male", "bpl_male", "wbb_female")}


@lru_cache(3)
def games(which):
    out = []
    if which == "old baseball":
        with zipfile.ZipFile(ROOT / "retrosheet/gameinfo.zip") as z, z.open("gameinfo.csv") as raw:
            for r in csv.DictReader(io.TextIOWrapper(raw, encoding="utf8")):
                if int(r["season"]) > 1960 or r["gametype"] != "regular":
                    continue
                if r["vruns"].isdigit() and r["hruns"].isdigit() and r["vruns"] != r["hruns"] and not r["forfeit"]:
                    d = r["date"]
                    at = _day(f"{d[:4]}-{d[4:6]}-{d[6:]}") + 3600 * int(r["number"] or 0)
                    out.append(_game(r["gid"], at, r["season"], r["hometeam"], r["visteam"], False,
                                     int(r["hruns"]) - int(r["vruns"])))
    elif which == "college baseball":
        for path in sorted((ROOT / "collegebaseball").glob("*.csv.gz")):
            held = {}
            with gzip.open(path, "rt", encoding="utf8", errors="replace") as f:
                for r in csv.DictReader(f):
                    if r["runs_total"].isdigit():
                        held.setdefault(r["contest_id"], {})[r["home_away"]] = r
            for k, x in held.items():
                if set(x) == {"home", "away"} and x["home"]["runs_total"] != x["away"]["runs_total"]:
                    try:
                        at = datetime.strptime(x["home"]["game_date"][:10], "%m/%d/%Y").replace(tzinfo=UTC).timestamp()
                    except ValueError:
                        continue
                    out.append(_game(k, at, x["home"]["season"], x["home"]["team"], x["away"]["team"], False,
                                     int(x["home"]["runs_total"]) - int(x["away"]["runs_total"])))
    else:
        with zipfile.ZipFile(ROOT / f"othercricket/{which}_csv2.zip") as z:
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


def jobs():
    out = []
    for sport, some in SPORTS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                # The leagues are short, and are counted on what they have from 200 games up.
                after = min(MOST, max(200 if "ale" in k else 400, size))
                room = n - size - after
                if room >= 0:
                    many = min(6, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, which = job
    part = games(which)[at:at + size + after]
    old = replace(fit(part[:size], home="ale" not in which).settings, ends=())
    got = [replay(part, x)[0][size:] for x in (old, replace(old, ends=ENDS))]
    lost = [np.array([surprise(g, f) for g, f in x]) for x in got]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in got[0]]
    return job, lost, week


def measure():
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
        by = {k: resampled([r for r in got if r[0][0] == k], 1, 0, sizes, seed=627) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: {str(z): [float(np.concatenate([r[1][i] for r in got if r[0][:2] == (k, z)]).mean())
                                 for i in (0, 1)] for z in SIZES if any(r[0][:2] == (k, z) for r in got)}
                    for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for some in SPORTS.values():
            for k in some:
                g = games(k)
                day = [datetime.fromtimestamp(x.contest.at, UTC).date().isoformat() for x in (g[0], g[-1])]
                print(k, len(g), *day, "sides", len({t for x in g for t in (*x.contest.home, *x.contest.away)}),
                      dict(Counter(j[1] for j in jobs() if j[4] == k)))
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(ends=ENDS, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W627")
        assert json.loads(FROZEN.read_text()) == dict(ends=list(ENDS), windows=[list(j) for j in jobs()])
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
        print("largest difference from the W627 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W627 count is not reproduced")
