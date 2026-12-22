"""W618: a start that knows how sports differ, in five histories not used before."""

import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye.adapt import begin, fit, replay, surprise

from . import kin
from .newcomers import ROOT, _cricket, _day, _espn, _game, _tidy

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen23.json", HERE / "results25.json"
SIZES, MOST = (100, 200, 400, 1000, 2500, 6000), 2000
SPORTS = {"australian football": "afl", "women's college basketball": "collegewomen",
          "women's internationals": "womensinternationals", "one-day cricket": "odis_male",
          "women's cricket": "t20s_female"}
LEFT_OUT = "tennis"
"""Its archives are for research only, so what ships may not lean on them."""


@lru_cache(2)
def games(sport):
    which, out = SPORTS[sport], []
    if which == "afl":
        for path in sorted((ROOT / "afl").glob("*.csv")):
            with path.open(encoding="utf8") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    score = [r[f"team_{k}_final_{x}"] for k in (1, 2) for x in ("goals", "behinds")]
                    if not all(score):
                        continue
                    score = [float(x) for x in score]
                    a, b = 6 * score[0] + score[1], 6 * score[2] + score[3]
                    out.append(_game(f"{r['year']}-{i}", _day(r["date"]), r["year"], r["team_1_team_name"],
                                     r["team_2_team_name"], False, a - b))
    elif which == "collegewomen":
        out = _espn("collegewomen/*.parquet")
    elif which == "womensinternationals":
        with (ROOT / "womensinternationals/results.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["home_score"].isdigit() and r["away_score"].isdigit():
                    out.append(_game("-".join((r["date"], r["home_team"], r["away_team"])), _day(r["date"]),
                                     r["date"][:4], r["home_team"], r["away_team"], r["neutral"] == "TRUE",
                                     int(r["home_score"]) - int(r["away_score"])))
    else:
        out = _cricket(which)
    return _tidy(out)


def ways():
    """How sports differ, about the start they all have had: four directions, one spread long each."""
    _, cov = kin.kin(json.loads(kin.WIDE.read_text()), out=LEFT_OUT, centre=0.0)
    val, vec = np.linalg.eigh(cov)
    top = np.argsort(-val)[:4]
    return (vec[:, top] * np.sqrt(val[top])).T


def windows(n, size):
    after = min(MOST, n - size)
    if after < 400:
        return []
    many = min(12 if size < 1000 else 4, max(1, n // (size + after)))
    return [(int((n - size - after) * i / max(1, many - 1)), after) for i in range(many)]


def jobs():
    return [(sport, size, at, after) for sport in SPORTS for size in SIZES
            for at, after in windows(len(games(sport)), size)]


def found(learn, s, held):
    """The frozen way: four directions, and twice the usual cost of leaving the start."""
    way = np.array(held["ways"])
    return kin.near(learn, s, kin.numbers(kin.untuned(1.0, odds=False)), way.T @ way,
                    weight=held["weight"], most=4)[0]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after = job
    part = games(sport)[at:at + size + after]
    learn, home = part[:size], "cricket" not in sport
    s = begin(learn, home=home)
    ask = (s, fit(learn, s).settings, found(learn, s, json.loads(FROZEN.read_text())))
    lost = [np.array([surprise(g, f) for g, f in replay(part, x)[0][size:]]) for x in ask]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week


def resampled(some, new, old, sizes, draws=4000, seed=618):
    """The change averaged over sizes, and that with whole weeks resampled in each year."""
    held = {}
    for (_, size, *_), lost, week in some:
        if size in sizes:
            j = sizes.index(size)
            for w, d in zip(week, lost[new] - lost[old], strict=True):
                x = held.setdefault(w[0], {}).setdefault(w[1], np.zeros((len(sizes), 2)))
                x[j] += 1, d
    rng, add = np.random.default_rng(seed), np.zeros((draws, len(sizes), 2))
    total = np.zeros((len(sizes), 2))
    for weeks in held.values():
        x = np.array(list(weeks.values()))
        total += x.sum(0)
        add += np.tensordot(rng.multinomial(len(x), np.full(len(x), 1 / len(x)), size=draws), x, 1)
    has = total[:, 0] > 0
    return float((total[has, 1] / total[has, 0]).mean()), (add[:, has, 1] / np.maximum(1, add[:, has, 0])).mean(1)


def told(d, draws):
    return dict(delta=float(d), interval=[float(x) for x in np.quantile(draws, [0.025, 0.975])])


def measure():
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1:]))
    out = {}
    for name, old in (("beside today's", 1), ("beside the start", 0)):
        for band, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
            by = {k: resampled([r for r in got if r[0][0] == k], 2, old, sizes) for k in SPORTS}
            out[f"{name}, {band}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    out["loss"] = {k: {str(z): [float(np.concatenate([r[1][i] for r in got if r[0][:2] == (k, z)]).mean())
                                for i in range(3)] for z in SIZES if any(r[0][:2] == (k, z) for r in got)}
                   for k in SPORTS}
    out["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return out


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in SPORTS:
            g = games(k)
            day = lambda x: datetime.fromtimestamp(x.contest.at, UTC).date()  # noqa: E731
            print(k, len(g), day(g[0]), day(g[-1]), "teams", len({t for x in g for t in x.contest.home}),
                  "seasons", len({x.contest.season for x in g}), "turns",
                  sum(a.contest.season != b.contest.season for a, b in zip(g, g[1:], strict=False)),
                  "widest", max(abs(x.margin) for x in g), {z: len(windows(len(g), z)) for z in SIZES})
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
        print(kin.NAMES, "\n", np.round(ways(), 3))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(names=kin.NAMES, ways=np.round(ways(), 4).tolist(), weight=2.0,
                                          windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W618")
        assert json.loads(FROZEN.read_text())["windows"] == [list(j) for j in jobs()]
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name)
            for k, v in r.items():
                print("  ", k, v if name == "counted" else {z: [round(y, 4) for y in x] for z, x in v.items()}
                      if name == "loss" else (round(v["delta"], 5), [round(x, 5) for x in v["interval"]]))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W618 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W618 count is not reproduced")
