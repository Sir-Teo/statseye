"""W616: settings that a sport finds from its own past games.

``selftune.fit`` is given the first part of a sport's history and starts from numbers that
sport had no part in. What it finds is counted on the later part, beside the start. No odds.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from statseye.presets import untuned
from statseye.skill import Contest, Kind

from . import blind, data, decades, depth, rink
from .blend import interval
from .selftune import Played, fit, replay, surprise

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen21.json", HERE / "results23.json"
SHARED = Path(".data/climb/shared.json")
"""Starts tuned on three of the four sports, for the fourth. See W614."""
DEVELOP = {"nba": "nba", "nfl": "nfl", "D1": "soccer", "E0": "soccer", "F1": "soccer", "atp": "tennis"}


def history(rows):
    """Sides and scores only."""
    out = []
    for m, *_ in rows:
        sides = [{"team:" + side[0][0]: 1.0} for side in (m.home, m.away)]
        out.append(Played(Contest(m.event, float(m.cut), str(m.season), *sides, bool(m.neutral)),
                          float(m.margin), float(m.ready)))
    return out


def start(sport, v):
    v = blind.plainly(v, sport)
    return untuned(v["scale"], draws=blind.DRAWS.get(sport, 0.0), home=sport != "tennis", odds=False,
                   noise=v["noise"], cap=v["cap"], out=v["out"], stray=v["out"] * 1.2,
                   home_drift=v["home_drift"],
                   kinds={"team": Kind(v["team_sd"], v["team_drift"], v["team_carry"])})


def later(games, share, settings):
    """Loss on who won over the games after the first ``share``."""
    told, _ = replay(games, settings)
    return np.array([surprise(g, f) for g, f in told[int(share * len(games)):]])


def trial(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    league, share, give, steps, check = job
    sport = DEVELOP[league]
    rows = blind.known(sport, league)
    games = history(rows)
    s = start(sport, json.loads(SHARED.read_text())[sport]["settings"])
    cut = int(share * len(games))
    found = fit(games[:cut], s, give=give, check=check,
                steps=() if steps == "win" else (-s.scale / 2, s.scale / 2))
    a, b = later(games, share, s), later(games, share, found.settings)
    return job, len(a), float(a.mean()), float(b.mean()), found.tries, found.kept


LEAGUES = ("I1", "SP1", *data.MORE)
TESTED = {"hockey": ["nhl"], "baseball": ["mlb"], "soccer": LEAGUES, "nba": ["nba"], "nfl": ["nfl"],
          "tennis": ["atp-old", "wta-old"]}


def past(sport, k):
    """A held-out history, sides and scores only, and the start for it."""
    if sport in ("hockey", "baseball"):
        rows = (rink.games(range(2010, 2028), data.KEY) if sport == "hockey" else
                depth.games([*depth.OLD, *depth.HELD], data.KEY))
        return [Played(Contest(g["event"], g["at"] - 1800, g["season"], {"team:" + g["home"]: 1.0},
                               {"team:" + g["away"]: 1.0}), g["margin"], g["at"] + 43200)
                for g in rows], untuned(2.5 if sport == "hockey" else 4.4, odds=False)
    if sport == "tennis":
        rows = [(m,) for m in decades.load(k[:3], True, data.KEY)[0]]
    else:
        rows = blind.known(sport, k, sealed=True, key=data.KEY)
        rows = [r for r in rows if sport == "soccer" or r[0].season <= (2021 if sport == "nba" else 2011)]
    return history(rows), start(sport, json.loads(FROZEN.read_text())[sport])


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, k, check = job
    games, s = past(sport, k)
    games.sort(key=lambda g: (g.contest.at, g.contest.event))
    forget = 400 if sport == "tennis" else None
    cut = len(games) // 3
    found = fit(games[:cut], s, check=check, forget=forget)
    lost = [np.array([surprise(g, f) for g, f in replay(games, x, forget=forget)[0][cut:]])
            for x in (s, found.settings)]
    week = [(k, int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7))
            for g in games[cut:]]
    return job, cut, found.tries, found.kept, lost, week, found.settings.to_dict()


def pooled(by, draws=4000, seed=616):
    """The mean over sports of their mean change, whole weeks resampled in each year."""
    rng, total = np.random.default_rng(seed), np.zeros(draws)
    for d, week in by.values():
        held, add = {}, np.zeros((draws, 2))
        for w, x in zip(week, d, strict=True):
            c = held.setdefault(w[:2], {}).setdefault(w[2], [0, 0.0])
            c[0] += 1
            c[1] += x
        for weeks in held.values():
            x = np.array(list(weeks.values()))
            add += rng.multinomial(len(x), np.full(len(x), 1 / len(x)), size=draws) @ x
        total += add[:, 1] / add[:, 0] / len(by)
    return [float(x) for x in np.quantile(total, [0.025, 0.975])]


def measure():
    body = {}
    with ProcessPoolExecutor(16) as pool:
        got = list(pool.map(one, [(s, k, c) for c in (0, 1 / 3) for s, ks in TESTED.items() for k in ks]))
    for name, check in (("fitted", 0), ("checked, looked at", 1 / 3)):
        by, out = {}, {}
        for sport in TESTED:
            some = [r for r in got if r[0][0] == sport and r[0][2] == check]
            a, b = (np.concatenate([r[4][i] for r in some]) for i in (0, 1))
            week = [w for r in some for w in r[5]]
            by[sport] = b - a, week
            out[sport] = dict(
                games=len(a), start=float(a.mean()), found=float(b.mean()),
                delta=float((b - a).mean()), interval=interval([(None, None, None, w) for w in week], b - a),
                fitted_on={r[0][1]: r[1] for r in some}, tries=max(r[2] for r in some),
                kept=sum(r[3] for r in some),
                each={r[0][1]: float((r[4][1] - r[4][0]).mean()) for r in some})
        out["mean"] = dict(delta=float(np.mean([d.mean() for d, _ in by.values()])), interval=pooled(by))
        body[name] = out
    return body


if __name__ == "__main__":
    if sys.argv[1] == "design":
        ways = list(product((0.25, 0.5, 0.75), (0.5, 1.0, 3.0), ("win", "margins"), (0, 1 / 3)))
        jobs = [(k, *w) for k in DEVELOP for w in ways]
        with ProcessPoolExecutor(18) as pool:
            got = list(pool.map(trial, jobs))
        for way in product((0.5, 1.0, 3.0), ("win", "margins"), (0, 1 / 3)):
            some = [r for r in got if r[0][2:] == way]
            print("give", way[0], way[1], "checked" if way[2] else "not checked", "mean change",
                  round(float(np.mean([r[3] - r[2] for r in some])), 5), "worst",
                  round(max(r[3] - r[2] for r in some), 4), {
                      k: [round(r[3] - r[2], 4) for r in some if r[0][0] == k] for k in DEVELOP},
                  "kept", sum(r[5] for r in some), "of", len(some))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(SHARED.read_text())
        FROZEN.write_text(json.dumps({k: kept[k]["settings"] for k in blind.SPORTS}, indent=1,
                                     sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W616")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, out in body.items():
            print(name, "MEAN", round(out["mean"]["delta"], 5), [round(x, 5) for x in out["mean"]["interval"]])
            for sport, r in out.items():
                if sport != "mean":
                    print(f"  {sport:9}", r["games"], round(r["start"], 5), round(r["found"], 5),
                          round(r["delta"], 5), [round(x, 5) for x in r["interval"]], "kept", r["kept"],
                          {k: round(x, 4) for k, x in r["each"].items()}, "tries", r["tries"])
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        for body in (kept, now):  # A number that no game here uses is no longer tried (W617).
            for out in body.values():
                for r in out.values():
                    r.pop("tries", None)
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W616 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W616 count is not reproduced")
