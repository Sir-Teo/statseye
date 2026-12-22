"""W624: the width of a draw found from the draws, on histories not used before."""

import csv
import io
import json
import os
import sys
import tarfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from math import exp
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import _search, replay, surprise

from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen27.json", HERE / "results29.json"
PULL = 0.1
SIZES = (100, 200, 400, 1000, 2500, 6000)
MOST = 1500
SPORTS = {"English lower leagues": ("eng.2", "eng.3", "eng.4"), "Bundesliga": ("de.1",),
          "internationals before 1990": ("nations",), "NFL before 1974": ("nfl",)}


def plain(games):
    """The search that has shipped since W618, without what may be done after it."""
    return adapt.fit(games, ends=False) if "ends" in adapt.fit.__kwdefaults__ else adapt.fit(games)


def ends(games, s, warm=0.2):
    """The width of a draw and the spread, likeliest to give the ends that came.

    The filter learns from margins and never reads either, so its forecasts are kept and only
    read again.
    """
    kept = replay(games, s)[0][int(warm * len(games)):]

    def put(at):
        band, out = (exp(PULL * x) for x in at)
        return replace(s, band=s.band * band, out=s.out * out, stray=s.stray * out)

    def count(at):
        x = put(at)
        a, b = (x.out * x.scale) ** 2, (x.stray * x.scale) ** 2
        lost = sum(surprise(g, replace(f, level=x.band * x.scale, close=(a + f.doubt**2) ** 0.5,
                                       spread=(b + f.doubt**2) ** 0.5)) for g, f in kept)
        return lost + sum(v * v for v in at) / 2, x

    return _search(count, [1.0, 1.0], 0.1, 12)[1][1]


@lru_cache(3)
def games(which):
    out = []
    if which in ("eng.2", "eng.3", "eng.4", "de.1"):
        country = "england" if which[0] == "e" else "deutschland"
        last = 2018 if country == "england" else 2010
        with tarfile.open(ROOT / f"footballcsv-{country}/{country}.tar.gz") as t:
            for m in t.getmembers():
                p = m.name.split("/")
                if p[-1] != which + ".csv" or int(p[-2][:4]) >= last:
                    continue
                for r in csv.DictReader(io.StringIO(t.extractfile(m).read().decode("utf8"))):
                    score = (r["FT"] or "").split("-")
                    if len(score) == 2 and all(x.strip().isdigit() for x in score):
                        at = datetime.strptime(r["Date"], "%a %b %d %Y").replace(tzinfo=UTC).timestamp()
                        out.append(_game("|".join((p[-2], r["Date"], r["Team 1"], r["Team 2"])), at, p[-2][:4],
                                         r["Team 1"], r["Team 2"], False, int(score[0]) - int(score[1])))
    elif which == "nations":
        with (ROOT / "internationals/results.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["date"] < "1990" and r["home_score"].isdigit() and r["away_score"].isdigit():
                    out.append(_game("-".join((r["date"], r["home_team"], r["away_team"])), _day(r["date"]),
                                     r["date"][:4], r["home_team"], r["away_team"], r["neutral"] == "TRUE",
                                     int(r["home_score"]) - int(r["away_score"])))
    else:
        with (ROOT / "nflelo/nfl_games.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if int(r["season"]) < 1974 and r["score1"].isdigit() and r["score2"].isdigit():
                    out.append(_game("-".join((r["date"], r["team1"], r["team2"])), _day(r["date"]), r["season"],
                                     r["team1"], r["team2"], r["neutral"] == "1", int(r["score1"]) - int(r["score2"])))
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
    old = plain(part[:size]).settings
    got = [replay(part, x)[0][size:] for x in (old, ends(part[:size], old))]
    lost = [np.array([surprise(g, f) for g, f in x]) for x in got]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in got[0]]
    draws = [float(np.mean([f.chances[1] if len(f.chances) == 3 else 0.0 for _, f in x])) for x in got]
    return job, lost, week, [*draws, float(np.mean([g.margin == 0 for g, _ in got[0]]))]


def measure():
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=624) for k in SPORTS}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: {str(z): [float(np.concatenate([r[1][i] for r in got if r[0][:2] == (k, z)]).mean())
                                 for i in (0, 1)] for z in SIZES if any(r[0][:2] == (k, z) for r in got)}
                    for k in SPORTS}
    body["draws told before, after, and came"] = {
        k: np.mean([r[3] for r in got if r[0][0] == k], axis=0).tolist() for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for sport, some in SPORTS.items():
            for k in some:
                g = games(k)
                day = [datetime.fromtimestamp(x.contest.at, UTC).date().isoformat() for x in (g[0], g[-1])]
                print(sport, k, len(g), *day, "teams", len({t for x in g for t in x.contest.home}),
                      {z: sum(j[1] == z and j[4] == k for j in jobs()) for z in SIZES})
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "design":  # On histories already used only.
        from . import level

        for k, size in (("internationals", 1000), ("women's internationals", 400), ("soccer N1", 400),
                        ("australian football", 1000), ("nfl", 1000)):
            rows = level.games(k)[:size + 1000]
            s = plain(rows[:size]).settings
            print(k, *(round(1e4 * float(np.mean([surprise(g, f) for g, f in replay(rows, x)[0][size:]])), 1)
                       for x in (s, level.tuned(rows[:size], s, 0.1, 0.1), ends(rows[:size], s))))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(pull=PULL, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W624")
        held = json.loads(FROZEN.read_text())
        assert held == dict(pull=PULL, windows=[list(j) for j in jobs()])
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
        print("largest difference from the W624 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W624 count is not reproduced")
