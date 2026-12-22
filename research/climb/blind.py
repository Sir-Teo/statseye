"""W614: settings for whoever has no odds.

The NBA, NFL, soccer and tennis settings were chosen with past closing prices to learn from.
Many who use a filter for any sport will have results only. Here no price is ever told to it.
Closing prices only judge the settings, on development games.
"""

import functools
import json
import os
import sys
from math import erf, log, sqrt
from pathlib import Path

import numpy as np

from . import data, depth, diamond, gridiron, rink
from .blend import interval
from .extra import enrich
from .model import forecasts, prepared
from .score import games as load

LEVEL = 1 - 0.05 / 8

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen19.json", HERE / "results21.json"
W1 = json.loads((HERE / "frozen.json").read_text())["settings"]
SHIPPED = {"nba": W1["nba"], "nfl": W1["nfl"], "soccer": W1["soccer"],
           "tennis": json.loads((HERE / "frozen2.json").read_text())["settings"]["tennis"],
           "soccer-lineups": json.loads((HERE / "frozen3.json").read_text())["settings"]["soccer"],
           "nfl-passer": json.loads((HERE / "frozen14.json").read_text())["passer"]}
LEAGUES = {"nba": ["nba"], "nfl": ["nfl"], "soccer": ["D1", "E0", "F1"], "tennis": ["atp"],
           "soccer-lineups": ["D1", "E0", "F1"], "nfl-passer": ["nfl"]}
FIXED = ("home", "home_sd", "scale", "classes", "band", "line", "stray")
STATE = {}


def without(rows):
    """The same games with every price of the past taken away from what is learned."""
    for m in rows:
        m.line = None
        m.measures.pop("open", None)
    return rows


def known(sport, league, told=False, sealed=False, key=None):
    """The games of a league as the preset of this name needs them."""
    if sport == "nfl-passer":
        rows = gridiron.games(sealed, key)
        if not told:
            without([m for m, *_ in rows])
        return rows
    rows = load(league, sealed, key)
    if sport == "soccer-lineups":
        enrich(rows, league)
    return prepared(rows if told else without(rows))


def ask(rows, v):
    return (gridiron.run if "f_record" in v else forecasts)(rows, v)


def setup(sport, told=False):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    STATE.clear()
    STATE.update({k: known(sport, k, told) for k in LEAGUES[sport]})


def parts(rows, league, v):
    """Loss against what came and against the closing chance, game by game, with the season."""
    out = []
    for (m, *_), f in zip(rows, ask(rows, v), strict=True):
        if data.scored(m, league) and m.close is not None:
            q = f.chances
            out.append((data.logloss(q, data.outcome(m, len(q))),
                        -sum(x * log(max(1e-12, y)) for x, y in zip(m.close, q, strict=True)), m.tip))
    return out


def score(v):
    if v["classes"] == 2:
        v["stray"] = v["out"]
    try:
        each = {k: parts(rows, k, v) for k, rows in STATE.items()}
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    x = np.array([r for rows in each.values() for r in rows])
    half = x[:, 2] < np.median(x[:, 2])
    both = (x[:, 0] + x[:, 1]) / 2
    return float(both.mean()), float(x[:, 0].mean()), {
        "near": float(x[:, 1].mean()), "early": float(both[half].mean()), "late": float(both[~half].mean())}


SPORTS = ("nba", "nfl", "soccer", "tennis")
TODAY = dict(noise=0.43, cap=1.9, out=0.91, spare=0.98 / 0.91, home_drift=0.003, team_sd=0.43,
             team_drift=0.0144, team_carry=0.55)
"""What ``untuned`` starts from, which came from settings that were told past prices."""
DRAWS = {"nfl": 0.0025, "soccer": 0.25}
ALL = {}


def plainly(v, sport):
    """The shared numbers with the plain facts of a sport: its scale, draws, and home side."""
    home = sport != "tennis"
    v = {k: x for k, x in v.items() if k != "spare"} | dict(
        stray=v["out"] * min(1.3, max(0.8, v["spare"])), scale=SHIPPED[sport]["scale"],
        classes=SHIPPED[sport]["classes"], home=0.17 * home, home_sd=0.1 * home)
    if sport in DRAWS:
        lo, hi = 0.0, 5.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if erf(mid / v["out"] / sqrt(2)) < DRAWS[sport] else (lo, mid)
        v["band"] = lo
    return v


def together(sports):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    for sport in sports:
        setup(sport)
        rows = dict(STATE)
        held = [(m, data.outcome(m, len(m.close))) for k, x in rows.items() for m, *_ in x
                if data.scored(m, k) and m.close is not None]
        close = np.mean([-sum(x * log(x) for x in m.close if x > 0) for m, _ in held])
        often = np.mean([m.close for m, _ in held], axis=0)
        ALL[sport] = rows, float(close), float(-np.sum(often * np.log(often)) - close)


def shared(v):
    """How much of the way from knowing nothing to the closing price is left, over the sports."""
    left, each = [], {}
    for sport, (rows, close, room) in ALL.items():
        try:
            x = np.array([r for k, g in rows.items() for r in parts(g, k, plainly(v, sport))])
        except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
            return 9.0, 9.0, {}
        each[sport] = float(x[:, :2].mean())
        left.append((each[sport] - close) / room)
    return float(np.mean(left)), max(left), each


def spread(rows, league, v):
    """The spread of a margin beside the forecast one, in scales, within what a filter allows."""
    x = [(m.margin - f.mean) ** 2 - f.doubt**2 for (m, *_), f in zip(rows, ask(rows, v), strict=True)
         if data.scored(m, league)]
    return x, v["scale"]


def held(sport):
    """The held-out games of a preset by league, whole, and which of them count."""
    if sport in ("nfl", "nfl-passer"):
        rows = known(sport, "nfl", sealed=True, key=data.KEY)
        return {"nfl": (rows, [i for i, (m, *_) in enumerate(rows)
                               if 2001 <= m.season <= 2014 or m.season == 2026])}
    leagues = {"nba": ["nba"], "tennis": ["wta"]}.get(sport, ["I1", "SP1", *data.MORE])
    out = {}
    for k in leagues:
        rows = known(sport, k, sealed=True, key=data.KEY)
        out[k] = rows, [i for i, (m, *_) in enumerate(rows) if data.scored(m, k, True) and m.close]
    return out


def compare(lost, weeks):
    lost = {k: np.array(x) for k, x in lost.items()}
    d = lost["no odds"] - lost["shipped"]
    return dict(games=len(d), loss={k: float(x.mean()) for k, x in lost.items()},
                less=dict(delta=float(d.mean()), interval=interval(weeks, d, level=LEVEL)))


def tell(sport, v):
    lost, weeks = {k: [] for k in ("shipped", "no odds", "close")}, []
    for k, (rows, late) in held(sport).items():
        told = {"shipped": ask(rows, SHIPPED[sport]), "no odds": ask(rows, v)}
        for i in late:
            m = rows[i][0]
            y = data.outcome(m, len(m.close))
            for n, f in told.items():
                lost[n].append(data.logloss(f[i].chances, y))
            lost["close"].append(data.logloss(m.close, y))
            weeks.append((None, None, None, (k, m.season, int((m.tip / 86400 + 3) // 7))))
    return compare(lost, weeks)


def sides(rows, first, settings):
    """A sport nobody tuned: sides and scores only, each day asked before it is learned."""
    from statseye.skill import Contest, Skill

    lost, weeks = {k: [] for k in settings}, []
    for name, s in settings.items():
        model, waiting, at = Skill(s), [], 0
        for g in rows:
            while at < len(waiting) and waiting[at][0]["at"] + 43200 <= g["at"] - 1800:
                model.learn(waiting[at][1], waiting[at][0]["margin"])
                at += 1
            c = Contest(g["event"], g["at"] - 1800, g["season"], {"team:" + g["home"]: 1.0},
                        {"team:" + g["away"]: 1.0})
            if int(g["season"]) >= first:
                lost[name].append(data.logloss(model.forecast(c).chances, int(g["margin"] > 0)))
            waiting.append((g, c))
    late = [g for g in rows if int(g["season"]) >= first]
    weeks = [(None, None, None, ("x", g["season"], int((g["at"] / 86400 + 3) // 7))) for g in late]
    won = float(np.mean([g["margin"] > 0 for g in late]))
    lost["plain"] = [-log(won if g["margin"] > 0 else 1 - won) for g in late]
    return compare(lost, weeks)


def start(scale, v=None):
    from statseye.skill import Kind, Settings

    if v is None:
        return Settings(scale=scale)
    return Settings(scale=scale, kinds={"team": Kind(v["team_sd"], v["team_drift"], v["team_carry"])},
                    **{k: v[k] for k in ("noise", "cap", "out", "stray", "home_drift")})


def measure():
    v = json.loads(FROZEN.read_text())
    body = {s: tell(s, v[s]) for s in SHIPPED}
    for name, rows, first, scale in (
            ("untuned, hockey", rink.games(range(2010, 2028), data.KEY), 2011, 2.5),
            ("untuned, baseball", depth.games([*depth.OLD, *depth.HELD], data.KEY), 1961, 4.4)):
        body[name] = sides(rows, first, {"shipped": start(scale), "no odds": start(scale, v["untuned"])})
    return body


def show(body):
    for name, r in body.items():
        print(f"{name:18}", r["games"], {k: round(x, 5) for k, x in r["loss"].items()},
              round(r["less"]["delta"], 5), [round(x, 5) for x in r["less"]["interval"]])


if __name__ == "__main__":
    if sys.argv[1] == "look":
        for sport, v in SHIPPED.items():
            for told in (True, False):
                setup(sport, told)
                s = score(dict(v))
                print(sport, "told past prices" if told else "told none", [round(x, 5) for x in s[:2]],
                      {k: round(x, 5) for k, x in s[2].items()})
    elif sys.argv[1] == "tune":
        path = Path(".data/climb/blind.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for sport in sys.argv[2:]:
            tried = [diamond.search(SHIPPED[sport], s, setup=functools.partial(setup, sport),
                                    score=score, fixed=FIXED) for s in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            if v["classes"] == 2:
                v["stray"] = v["out"]
            kept[sport] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            path.write_text(json.dumps(kept, indent=1))
            print(sport, [round(x[1][0], 5) for x in tried], "came", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()},
                  {k: (round(SHIPPED[sport][k], 3), round(x, 3)) for k, x in v.items()
                   if k not in FIXED}, flush=True)
    elif sys.argv[1] == "shared":
        path = Path(".data/climb/shared.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for gone in (*SPORTS, None):
            use = [x for x in SPORTS if x != gone]
            v, best = min((diamond.search(TODAY, i, setup=functools.partial(together, use),
                                          score=shared, rounds=30) for i in (0,)), key=lambda x: x[1][0])
            kept[str(gone)] = dict(settings=v, objective=best[0], each=best[2])
            path.write_text(json.dumps(kept, indent=1))
            print("without", gone, round(best[0], 4), {k: round(x, 4) for k, x in v.items()}, flush=True)
            if gone:
                ALL.clear()
                together([gone])
                print("   on", gone, "today", {k: round(x, 5) for k, x in shared(TODAY)[2].items()},
                      "shared", {k: round(x, 5) for k, x in shared(v)[2].items()}, flush=True)
                ALL.clear()
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept, body, ratios = json.loads(Path(".data/climb/blind.json").read_text()), {}, []
        for sport in SHIPPED:
            v = body[sport] = kept[sport]["settings"]
            if sport != "tennis":  # Its margins are only won or lost.
                setup(sport)
                x = [y for k, rows in STATE.items() for y in spread(rows, k, v)[0]]
                v["stray"] = min(1.34, max(0.76, np.mean(x) ** 0.5 / v["scale"] / v["out"])) * v["out"]
                ratios.append(v["stray"] / v["out"])
                print(sport, "out", round(v["out"], 3), "stray", round(v["stray"], 3))
        v = json.loads(Path(".data/climb/shared.json").read_text())["None"]["settings"]
        x = []
        for sport in ("nba", "nfl", "soccer"):
            setup(sport)
            w = plainly(v, sport)
            x.append(np.mean([y for k, rows in STATE.items() for y in spread(rows, k, w)[0]])
                     ** 0.5 / w["scale"])
        v["stray"] = min(1.34 * v["out"], float(np.mean(x)))
        v.pop("spare")
        body["untuned"] = v
        print("untuned", {k: round(x, 4) for k, x in v.items()}, "strays", np.round(x, 3))
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True, default=float) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W614")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W614 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W614 count is not reproduced")
