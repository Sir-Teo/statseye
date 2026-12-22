"""W605: the listed starting quarterback's own record in American football.

His expected points added per play, passing and running, before the game. Who else plays is not
used: reserves come on once a game is decided, so a list of who did play tells how it went.
"""

import json
import os
import sys
from math import log
from pathlib import Path

import numpy as np

from statseye.record import Record
from statseye.refresh import edge
from statseye.skill import Skill

from . import data, diamond
from .blend import interval
from .extra import ROOT
from .model import _contest, settings

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen14.json", HERE / "results16.json"
PLAYS = 38 / 14
"""Plays a quarterback has a hand in, over the scale of a margin."""


def games(sealed=False, key=None):
    rows, did = data.nfl(sealed, key), {}
    for y in {m.season for m in rows}:
        for g, who, position, _, _, plays, good, *_ in json.loads(
                (ROOT / f"nflplayers/players-{y}.json").read_text()):
            if position == "QB" and plays:
                did.setdefault(g, []).append(("qb:" + who, plays, good))
    return [(m, _contest(m, m.home, m.away, m.factors), did.get(m.event, [])) for m in rows]


def run(rows, v):
    model = Skill(settings(v))
    record = Record(v["half"], v["prior"]) if "f_record" in v else None
    waiting, out, first = sorted(rows, key=lambda r: (r[0].ready, r[0].event)), [], 0
    asked = {}
    for m, ask, _ in rows:
        while waiting[first][0].ready <= m.cut:
            r, _, did = waiting[first]
            first += 1
            model.learn(asked[r.event], r.margin, r.line)
            if record:
                for who, plays, good in did:
                    record.add(who, r.tip, plays, good)
        if record:
            ask.factors.update(record.factors(m.home[1][0], m.away[1][0], m.cut, PLAYS))
        asked[m.event] = ask
        out.append(model.forecast(ask))
    return out


ROWS = []


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    ROWS.extend(games())


def losses(rows, told):
    came, near = [], []
    for (m, *_), f in zip(rows, told, strict=True):
        came.append(data.logloss(f.chances, data.outcome(m, 3)))
        near.append(-sum(x * log(max(1e-12, y)) for x, y in zip(m.close, f.chances, strict=True)))
    return np.array(came), np.array(near)


def score(v):
    try:
        came, near = losses(ROWS, run(ROWS, v))
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    year = np.array([m.season for m, *_ in ROWS])
    late = year >= 2015
    each = {n: float(x[(year >= a) & (year <= b)].mean()) for n, x in (("came", came), ("near", near))
            for a, b in ((2015, 2019),)} | {
        "came late": float(came[year >= 2020].mean()), "near late": float(near[year >= 2020].mean())}
    return float((came[late].mean() + near[late].mean()) / 2), float(came[late].mean()), each


BASE = json.loads((HERE / "frozen.json").read_text())["settings"]["nfl"]
STEPS = {"base": BASE, "passer": BASE | dict(f_record=0.5, f_unknown=0.05, half=500.0, prior=300.0)}
FIXED = ("home", "home_sd", "band", "classes", "scale")


def measure():
    rows, frozen = games(True, data.KEY), json.loads(FROZEN.read_text())
    late = [i for i, (m, *_) in enumerate(rows) if 2001 <= m.season <= 2014 or m.season == 2026]
    loss, far = {}, {}
    side = lambda p: (edge((p[0] + p[1] / 2, p[2] + p[1] / 2)))  # noqa: E731
    close = np.array([side(rows[i][0].close) for i in late])
    for name, v in (("passer", frozen["passer"]), ("base", frozen["base"]), ("shipped", BASE)):
        rows = games(True, data.KEY)
        told = run(rows, v)
        loss[name] = losses(rows, told)[0][late]
        far[name] = (np.array([side(told[i].chances) for i in late]) - close) ** 2
    came = [data.outcome(rows[i][0], 3) for i in late]
    loss["close"] = np.array([data.logloss(rows[i][0].close, y) for i, y in zip(late, came, strict=True)])
    plain = json.loads((HERE / "frozen.json").read_text())["frequencies"]["nfl"]
    loss["plain"] = np.array([data.logloss(plain, y) for y in came])
    season = np.array([rows[i][0].season for i in late])
    week = [(None, None, None, ("nfl", rows[i][0].season, int((rows[i][0].tip / 86400 + 3) // 7)))
            for i in late]
    tell = lambda x: dict(delta=float(x.mean()), interval=interval(week, x))  # noqa: E731
    gap = loss["passer"] - loss["base"]
    return dict(games=len(late), loss={k: float(x.mean()) for k, x in loss.items()},
                **{f"passer_vs_{k}": tell(loss["passer"] - loss[k])
                   for k in ("base", "shipped", "close")},
                nearer_than_base=tell(far["passer"] - far["base"]),
                nearer_than_shipped=tell(far["passer"] - far["shipped"]),
                parts={n: float(gap[(season >= a) & (season <= b)].mean()) for n, a, b in (
                    ("2001-07", 2001, 2007), ("2008-14", 2008, 2014), ("2026", 2026, 2026))})


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        kept = {}
        for name, start in STEPS.items():
            tried = [diamond.search(start, s, setup=setup, score=score, fixed=FIXED) for s in (0, 1, 2)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(name, "objective", round(best[0], 5), "came", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()}, flush=True)
            print("    seeds", [round(x[1][0], 5) for x in tried],
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
        Path(".data/climb/gridiron.json").write_text(json.dumps(kept, indent=1))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/gridiron.json").read_text())
        FROZEN.write_text(json.dumps({k: x["settings"] for k, x in kept.items()}, indent=1,
                                     sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W605")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W605 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W605 count is not reproduced")
