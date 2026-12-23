"""How near ``fit`` comes to the closing price, with sides alone, with who starts, and with what they did.

    python -m research.climb.closing count
    python -m research.climb.closing verify

This measures and decides nothing: no setting was chosen by it, and most of these games were met in W649 or
W651. Each season is forecast with settings found from the last 6,000 games before it.
"""

import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye.adapt import fit, replay

from . import books, did, faceoff
from .newcomers import ROOT

RESULT = Path(__file__).parent / "results55.json"
FIRST = {"NBA": 2025, "NFL": 2017, "MLB": 2014, "NHL": 20132014}
WAYS = ("home share", "sides", "who starts", "what they did", "closing price")


def _basketball(some):
    """The home side's closing chance, by day, sides and margin."""
    name = dict(duckdb.sql(f"""select distinct cast(team_id as varchar), team_display_name
                               from read_parquet('{ROOT}/playerbox/nba-2026.parquet')""").fetchall())
    real = {(int(g.contest.at // 86400), *(name.get(next(iter(x))[5:]) for x in (g.contest.home, g.contest.away)), g.margin): g.contest.event
            for g in some}
    out = {}
    for path in sorted(ROOT.glob("nbaodds/*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if not r["home_score"] or not r["close_home_win_prob"]:
                    continue
                day = int(datetime.fromisoformat(r.get("date_et") or r["start_time_utc"][:10]).replace(tzinfo=UTC).timestamp() // 86400)
                sides = [r[x].replace("Los Angeles Clippers", "LA Clippers") for x in ("home_team", "away_team")]
                for near in (0, 1, -1):
                    if event := real.get((day + near, *sides, float(r["home_score"]) - float(r["away_score"]))):
                        out[event] = float(r["close_home_win_prob"])
                        break
    return out


@lru_cache(2)
def games(sport):
    some, numbers = {"NBA": lambda: did.basketball("nba"), "NFL": did.gridiron, "MLB": lambda: did.baseball(2012, 2021),
                     "NHL": did.hockey}[sport]()
    some = sorted((g._replace(did=numbers.get(g.contest.event)) for g in some), key=lambda g: (g.contest.at, g.contest.event))
    if sport == "NBA":
        some = [g for g in some if int(g.contest.season) >= 2020]
        return some, _basketball(some)
    if sport == "NFL":
        price = {}
        with (ROOT.parent / "nfl.csv").open() as f:
            for r in csv.DictReader(f):
                if r["home_moneyline"] and r["away_moneyline"]:
                    price[r["game_id"]] = books.chance(float(r["home_moneyline"]), float(r["away_moneyline"]))[0]
        return some, {k: v for k, v in price.items() if v}
    late = 43200 * (sport == "NHL")  # These carry the day alone, and that reader takes a time of day.
    rows = [dict(event=g.contest.event, at=g.contest.at + late, home=next(iter(g.contest.home))[5:],
                 away=next(iter(g.contest.away))[5:], margin=g.margin) for g in some]
    found = books.match(rows) if sport == "MLB" else faceoff.prices(rows)
    return some, {k: v[1] for k, v in found.items()}


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, season = job
    some, price = games(sport)
    now = [g for g in some if g.contest.season == season]
    past = [g for g in some if g.ready <= now[0].contest.at][-6000:]
    s = fit(past).settings
    usual = float(np.mean([g.margin > 0 for g in past if g.margin]))
    ways = [{g.contest.event: f.chances for g, f in replay(past + now, w)[0]}
            for w in (replace(s, people=(), did={}), replace(s, did={}), s)]
    out = []
    for g in now:
        if g.contest.event in price and g.margin:
            told = [w[g.contest.event] for w in ways]
            out.append((g.margin > 0, usual, *(c[-1] / (c[-1] + c[0]) for c in told), price[g.contest.event], (g.contest.at / 86400 + 3) // 7))
    return sport, np.array(out, float).reshape(-1, 7)


def _beside(y, ours, price, weight):
    """What our log odds are worth beside the price's, by logistic regression."""
    ours, price = (np.log(p / (1 - p)) for p in (ours, price))
    x, b = np.column_stack([np.ones(len(y)), price, ours - price]), np.array([0.0, 1.0, 0.0])
    for _ in range(25):
        q = 1 / (1 + np.exp(-x @ b))
        b += np.linalg.solve((x * (weight * q * (1 - q))[:, None]).T @ x, x.T @ (weight * (y - q)))
    return float(b[2])


def measure():
    jobs = [(k, s) for k, first in FIRST.items() for s in sorted({g.contest.season for g in games(k)[0] if g.contest.event in games(k)[1]})
            if int(s) >= first]
    with ProcessPoolExecutor(12) as ran:
        got = list(ran.map(one, jobs))
    body, rng = {}, np.random.default_rng(651)
    for k in FIRST:
        a = np.vstack([r for sport, r in got if sport == k])
        y, week = a[:, 0], np.unique(a[:, 6], return_inverse=True)[1]
        loss = -np.log(np.where(y[:, None] > 0, a[:, 1:6], 1 - a[:, 1:6]))
        n = week.max() + 1
        drawn = np.array([np.bincount(rng.integers(0, n, n), minlength=n)[week] for _ in range(1000)], float)
        behind = drawn @ (loss[:, 3] - loss[:, 4]) / drawn.sum(1)
        mean = loss.mean(0)
        body[k] = dict(games=len(y), loss=dict(zip(WAYS, map(float, mean), strict=True)),
                       captured={w: float((mean[0] - mean[j]) / (mean[0] - mean[4])) for j, w in enumerate(WAYS[1:4], 1)},
                       behind=[float(mean[3] - mean[4]), *map(float, np.quantile(behind, [0.025, 0.975]))],
                       beside=[_beside(y, a[:, 4], a[:, 5], np.ones(len(y))),
                               *map(float, np.quantile([_beside(y, a[:, 4], a[:, 5], w) for w in drawn[:400]], [0.025, 0.975]))])
    return body


if __name__ == "__main__":
    if sys.argv[1] == "count":
        found = measure()
        RESULT.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
        for sport, r in found.items():
            print(sport, r["games"], {k: round(v, 4) for k, v in r["loss"].items()}, {k: round(v, 3) for k, v in r["captured"].items()},
                  "behind", [round(x, 4) for x in r["behind"]], "weight beside the price", [round(x, 2) for x in r["beside"]])
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference", worst)
        if worst > 1e-9:
            raise SystemExit("the comparison with closing prices is not reproduced")
