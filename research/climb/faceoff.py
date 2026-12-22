"""W611: ice hockey against eleven seasons of prices.

The opening price is out before it is known who dresses and who is in goal. Here the shipped
filter, taught past closing prices, moves that opening price. Prices are from an archive of
unclear origin and are for research only: no setting fitted on them ships.
"""

import json
import os
import sys
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.hockey import Form
from statseye.record import Record
from statseye.refresh import edge
from statseye.skill import Contest, Skill

from . import data, diamond, rink
from .blend import interval
from .books import chance
from .extra import ROOT
from .market import fit, loss

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen16.json", HERE / "results18.json"
TUNED, HELD = range(2010, 2020), range(2020, 2028)
"""Seasons by the year they end. The later ones were read in W604, but never beside an opening price
of this archive."""
TEAMS = dict(zip(
    ("Bruins Flyers Maple_Leafs Canadiens Canucks Penguins Ducks Kings Red_Wings Senators "
     "Hurricanes Lightning Blue_Jackets Predators Stars Blackhawks Devils Capitals Islanders "
     "NY_Islanders Panthers St.Louis Wild Avalanche Flames Sharks Oilers Sabres Rangers Jets "
     "WinnipegJets Coyotes Arizonas Phoenix Golden_Knights Kraken SeattleKraken Tampa "
     "Tampa_Bay").split(),
    ("BOS PHI TOR MTL VAN PIT ANA LAK DET OTT CAR TBL CBJ NSH DAL CHI NJD WSH NYI NYI FLA STL "
     "MIN COL CGY SJS EDM BUF NYR WPG WPG ARI ARI ARI VGK SEA SEA TBL TBL").split(), strict=True))


def prices(rows, told=None):
    """The opening and closing home chance of each game with the same day, sides and margin."""
    real, told, out = {}, told if told is not None else {}, {}
    for g in rows:
        day = int(datetime.fromtimestamp(g["at"] - 7 * 3600, UTC).strftime("%Y%m%d"))
        home, away = ("ARI" if t == "PHX" else t for t in (g["home"], g["away"]))
        real[day, home, away] = g
    for r in json.loads((ROOT / "bookodds-nhl/nhl_archive_10Y.json").read_text()):
        h, a = (TEAMS.get(str(r[k]).replace(" ", "_")) for k in ("home_team", "away_team"))
        day = int(r["date"] or 0)
        if r["season"] == 2020 and day < 20200701:  # The first months of 2021 carry the year before.
            day += 10000
        g = real.get((day, h, a))
        if g is None:
            continue
        told["same day"] = told.get("same day", 0) + 1
        try:
            same = int(r["home_final"]) - int(r["away_final"]) == g["margin"]
        except (TypeError, ValueError):
            continue
        told["same margin"] = told.get("same margin", 0) + same
        (first, x), (last, y) = (chance(r[f"home_{k}_ml"], r[f"away_{k}_ml"]) for k in ("open", "close"))
        if same and x and y and 1.0 <= x <= 1.08 and 1.0 <= y <= 1.08:
            out[g["event"]] = first, last
    told["kept"] = len(out)
    return out


def run(rows, v, known):
    """The filter's forecasts, each with what is known of the two goalkeepers."""
    settings = rink.settings(v)
    if "line" in v:
        settings = replace(settings, line=v["line"])
    lines = {e: edge((1 - c, c)) * v["out"] * rink.SCALE for e, (_, c) in known.items()}
    model = Skill(settings)
    form = Form(v["skate_half"], v["skate_prior"],
                tuple(v[k] for k in ("w_goal", "w_assist", "w_block", "w_foul")))
    keeper, usual = Record(700.0, 1500.0), defaultdict(lambda: defaultdict(float))
    waiting, last, out, first = [], {}, [], 0
    for g in rows:
        cut = g["at"] - 1800
        while first < len(waiting) and waiting[first][0]["at"] + 43200 <= cut:
            r, came = waiting[first]
            first += 1
            model.learn(came, r["goals"], lines.get(r["event"]), {"shots": r["shots"]})
            form.add(r["at"], [(who, shot, goal, helped, block, foul) for
                               who, _, _, goal, helped, shot, block, foul, _ in r["did"]])
            for who, faced, stopped in r["saved"]:
                keeper.add(who, r["at"], faced, stopped)
            for team, who in zip((r["home"], r["away"]), r["starts"], strict=True):
                for k in usual[team]:
                    usual[team][k] *= 0.95
                usual[team][who] += 1
        tired = [g["at"] - last.get(t, -1e12) < 30 * 3600 for t in (g["home"], g["away"])]
        last[g["home"]] = last[g["away"]] = g["at"]
        ask = Contest(g["event"], cut, g["season"], {"team:" + g["home"]: 1.0},
                      {"team:" + g["away"]: 1.0}, factors=form.factors(cut, g["dressed"], tired))
        told = model.forecast(ask)
        waiting.append((g, ask))
        # How much better the man in goal is than the one usually there, in saves of 28 shots.
        swap = []
        for team, who in zip((g["home"], g["away"]), g["starts"], strict=True):
            n = sum(usual[team].values())
            mean = sum(w * keeper.ask(k, cut)[0] for k, w in usual[team].items()) / n if n else 0
            swap.append((keeper.ask(who, cut)[0] - mean if n else 0.0,
                         1 - usual[team].get(who, 0.0) / n if n else 0.0))
        out.append((told, (swap[0][0] - swap[1][0]) * 28, swap[0][1] - swap[1][1]))
    return out


def table(rows, v, known, first):
    """Filter, open, close, result, season, week, better man in goal, less usual man in goal."""
    out = []
    for g, (f, keep, odd) in zip(rows, run(rows, v, known), strict=True):
        if int(g["season"]) >= first and g["event"] in known:
            o, c = (edge((1 - p, p)) for p in known[g["event"]])
            out.append((edge(f.chances), o, c, float(g["margin"] > 0), int(g["season"]),
                        int((g["at"] / 86400 + 3) // 7), keep, odd))
    return np.array(out)


SHIPPED = json.loads((HERE / "frozen13.json").read_text())["skaters"]
STATE = {}


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    STATE["rows"] = rink.games(TUNED)
    STATE["known"] = prices(STATE["rows"])


def score(v):
    try:
        t = table(STATE["rows"], v, STATE["known"], 2013)
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    f, _, c, y, season, *_ = t.T
    p, q = (np.array([data.norm.cdf(x) for x in z]).clip(1e-9, 1 - 1e-9) for z in (f, c))
    came, near = loss(f, y), -(q * np.log(p) + (1 - q) * np.log(1 - p))
    both, early = (came + near) / 2, season < 2016
    return float(both.mean()), float(came.mean()), {
        "2013-15": float(both[early].mean()), "2016-19": float(both[~early].mean())}


def measure():
    from .starters import priced

    v, rows = json.loads(FROZEN.read_text()), rink.games(range(2010, 2028), data.KEY)
    known = prices(rows)
    recent = {e: (r["early"][-1], r["close"][-1]) for e, r in priced("nhl", rows).items()
              if e not in known}
    known |= recent
    told = {n: table(rows, v[n]["settings"], known, HELD[0]) for n in ("shipped", "taught")}
    o, c, y, season, week = told["shipped"][:, 1:6].T
    z = {"open": o * v["open"], "close": c * v["close"], "open as it is": o, "close as it is": c}
    for n, t in told.items():
        z |= {n: t[:, 0], f"open moved, {n}": np.c_[o, t[:, 0] - o] @ v[n]["open"],
              f"close moved, {n}": np.c_[c, t[:, 0] - c] @ v[n]["close"]}
    lost = {k: loss(x, y) for k, x in z.items()}
    weeks = [(None, None, None, ("nhl", int(a), int(b))) for a, b in zip(season, week, strict=True)]

    def tell(a, b, level=0.975):
        d = lost[a] - lost[b]
        return dict(delta=float(d.mean()), interval=interval(weeks, d, level=level),
                    seasons={str(int(s)): float(d[season == s].mean()) for s in sorted(set(season))})

    beside = {n: [x.tolist() for x in fit(np.c_[c, t[:, 0] - c], y)] for n, t in told.items()}
    return dict(
        games=len(y), each={str(int(s)): int((season == s).sum()) for s in sorted(set(season))},
        loss={k: float(x.mean()) for k, x in lost.items()},
        first=tell("open moved, shipped", "open"), second=tell("close moved, taught", "close"),
        looked_at=dict(taught_on_open=tell("open moved, taught", "open", 0.95),
                       shipped_on_close=tell("close moved, shipped", "close", 0.95),
                       filter_vs_open=tell("shipped", "open as it is", 0.95),
                       filter_vs_close=tell("shipped", "close as it is", 0.95),
                       moved_vs_close=tell("open moved, shipped", "close", 0.95)),
        weights_beside_close=beside,
        move_told=float(1 - np.mean((c - z["open moved, shipped"]) ** 2) / np.mean((c - o) ** 2)))


def show(t, name):
    f, o, c, y, season, week, keep, odd = t.T
    print(name, len(y), {k: round(float(loss(z, y).mean()), 5) for k, z in (
        ("filter", f), ("open", o), ("close", c))}, "rms from close: filter",
        round(float(np.sqrt(((f - c) ** 2).mean())), 4), "open", round(float(np.sqrt(((o - c) ** 2).mean())), 4))
    ways = {"open": np.c_[o], "+ filter": np.c_[o, f - o], "+ goal": np.c_[o, keep, odd],
            "+ both": np.c_[o, f - o, keep, odd], "close": np.c_[c], "close + filter": np.c_[c, f - c],
            "close + both": np.c_[c, f - c, keep, odd]}
    left = {}
    for k, x in ways.items():  # Each season by weights from the others.
        left[k] = np.zeros(len(y))
        for s in sorted(set(season)):
            left[k][season == s] = loss(x[season == s] @ fit(x[season != s], y[season != s])[0], y[season == s])
        w, se = fit(x, y)
        base = left["close" if k.startswith("close") else "open"]
        weeks = [(None, None, None, ("nhl", a, b)) for a, b in zip(season, week, strict=True)]
        print("  ", k, round(left[k].mean(), 5), "less price alone", round((left[k] - base).mean(), 5),
              [round(i, 5) for i in interval(weeks, left[k] - base)], "w", w.round(3), "se", se.round(3))
    x = np.c_[f - o, keep, odd]
    w = np.linalg.lstsq(x, c - o, rcond=None)[0]
    print("   move of the line on filter, goal, unusual:", w.round(3), "told",
          round(1 - float(((c - o - x @ w) ** 2).sum() / ((c - o) ** 2).sum()), 3))


def early(v):
    """The same, counted on the first half only."""
    whole, came, each = score(v)
    return each.get("2013-15", whole), came, each


START = rink.STEPS["skaters"] | {"line": 0.155}
STEPS = {"early": (START, early), "all": (SHIPPED | {"line": 0.155}, score)}


if __name__ == "__main__":
    if sys.argv[1] == "look":
        told = {}
        rows = rink.games(TUNED)
        known = prices(rows, told)
        print(told)
        show(table(rows, SHIPPED, known, 2012), "taught prices")
    elif sys.argv[1] == "tune":
        path = Path(".data/climb/faceoff.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        setup()
        for name in sys.argv[2:]:
            start, count = STEPS[name]
            tried = [diamond.search(start, i, setup=setup, score=count, fixed=("home",))
                     for i in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            path.write_text(json.dumps(kept, indent=1))
            print(name, [round(x[1][0], 5) for x in tried], best[2],
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
            for first in (2012, 2016):
                show(table(STATE["rows"], v, STATE["known"], first), f"{name} from {first}")
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        setup()
        settings = {"shipped": SHIPPED,
                    "taught": json.loads(Path(".data/climb/faceoff.json").read_text())["all"]["settings"]}
        body = {}
        for n, v in settings.items():
            f, o, c, y, *_ = table(STATE["rows"], v, STATE["known"], 2012).T
            body[n] = dict(settings=v, open=fit(np.c_[o, f - o], y)[0].tolist(),
                           close=fit(np.c_[c, f - c], y)[0].tolist())
        body |= dict(open=float(fit(o[:, None], y)[0][0]), close=float(fit(c[:, None], y)[0][0]))
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W611")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W611 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W611 count is not reproduced")
