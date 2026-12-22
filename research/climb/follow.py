"""W625: the width of a draw learned as results come, on histories not used before."""

import csv
import io
import json
import os
import sys
import tarfile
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
FROZEN, RESULT = HERE / "frozen28.json", HERE / "results30.json"
ENDS = (0.2, 0.1, 0.004, 0.002)
SIZES = (100, 200, 400, 1000, 2500, 6000)
MOST = 1500
SPORTS = {"English first division, 1888 to 1992": ("eng.1",),
          "English lower divisions, 1892 to 1998": ("eng.2", "eng.3", "eng.3a", "eng.3b", "eng.4"),
          "Test cricket": ("tests",), "County Championship cricket": ("cch",)}


def plain(games, home):
    """What has shipped since W618: no ends learned."""
    return replace(fit(games, home=home).settings, ends=())


@lru_cache(3)
def games(which):
    out = []
    if which.startswith("eng"):
        last = 1992 if which == "eng.1" else 1998
        with tarfile.open(ROOT / "footballcsv-cache/cache.tar.gz") as t:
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
        return _tidy(out)
    with zipfile.ZipFile(ROOT / f"multiday/{which}_male_csv2.zip") as z:
        for name in sorted(z.namelist()):
            if not name.endswith("_info.csv"):
                continue
            seen, teams, days = {}, [], []
            for r in csv.reader(io.StringIO(z.read(name).decode("utf8"))):
                if r[:2] == ["info", "team"]:
                    teams.append(r[2])
                elif r[:2] == ["info", "date"]:
                    days.append(_day(r[2]))
                elif r[0] == "info" and len(r) == 3:
                    seen.setdefault(r[1], r[2])
            won, level = seen.get("winner"), seen.get("outcome") in ("draw", "tie")
            if len(teams) == 2 and (level or won in teams):
                teams.sort()  # As with the shorter game, nobody is put at home.
                g = _game(name.split("_")[0], min(days), seen["season"], *teams, True,
                          0 if level else 1 if won == teams[0] else -1)
                out.append(g._replace(ready=max(days) + 80000))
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
    old = plain(part[:size], which.startswith("eng"))
    got = [replay(part, x)[0][size:] for x in (old, replace(old, ends=ENDS) if old.band else old)]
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
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=625) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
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
            raise SystemExit("these histories were already scored for W625")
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
        print("largest difference from the W625 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W625 count is not reproduced")
