"""W604: ice hockey from shots and the skaters who dress.

Tuned on 2011-12 to 2018-19 and scored on later seasons only. A game won in a shootout is
learned as level, since the skaters' goals were. Each skater's record is what he did per game
lately, in goals, assists, shots, blocks and penalties, against what is usual.
"""

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from statseye.presets import untuned
from statseye.record import Record
from statseye.refresh import edge
from statseye.skill import Contest, Kind, Settings, Skill

from . import data, diamond, unseen
from .blend import interval
from .extra import ROOT
from .starters import priced, when

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen13.json", HERE / "results15.json"
TUNED, LATER = range(2010, 2020), range(2010, 2028)
WARM = 2011
"""The seasons up to this one only warm up."""
SCALE = 2.5


def games(years, key=None):
    if not set(years) <= set(TUNED) and key != data.KEY:
        raise PermissionError("later seasons are scored once")
    out = []
    for y in years:
        folder = "skaters" if y == 2010 else "oldgoalies" if y < 2023 else "goalies"
        body = json.loads((ROOT / f"{folder}/nhl-{y}.json").read_text())
        skated = json.loads((ROOT / f"skaters/skaters-{y}.json").read_text())
        starts, shots, saved = defaultdict(dict), Counter(), defaultdict(list)
        for g, side, who, first, faced, stopped in body["goalies"]:
            if first:
                starts[g][side] = who
            shots[g] += (faced or 0) * (1 if side == "away" else -1)
            if faced:
                saved[g].append((who, faced, stopped))
        for g, at, h, a, x, y_, *_ in body["games"]:
            did = skated.get(str(g), [])
            if x == y_ or not did:
                continue
            goals = sum(r[3] * (1 - 2 * r[1]) for r in did)
            out.append(dict(
                event=str(g), at=when(at), season=str(y), home=h, away=a, margin=float(x - y_),
                goals=float(goals), shots=shots[g], starts=(starts[g]["home"], starts[g]["away"]),
                saved=saved[g], did=did, dressed=tuple([r[0] for r in did if r[1] == s] for s in (0, 1))))
    return sorted(out, key=lambda g: (g["at"], g["event"]))


def settings(v):
    return Settings(
        scale=SCALE, noise=v["noise"], line=untuned(SCALE).line, cap=v["cap"], out=v["out"],
        stray=v["stray"], home=v["home"], home_sd=0.05, home_drift=0.001,
        kinds={"team": Kind(v["team_sd"], v["team_drift"], v["team_carry"])},
        factors={k[2:]: x for k, x in v.items() if k.startswith("f_")},
        measures={"shots": (v["g_shots"], v["s_shots"])} if "s_shots" in v else {})


def run(rows, v, lines=None):
    model = Skill(settings(v))
    skater = Record(v["skate_half"], v["skate_prior"]) if "f_skaters" in v else None
    keeper = Record(v["keep_half"], v["keep_prior"]) if "f_record" in v else None
    waiting, last, out, first = [], {}, [], 0
    for g in rows:
        cut = g["at"] - 1800
        while first < len(waiting) and waiting[first][0]["at"] + 43200 <= cut:
            r, came = waiting[first]
            first += 1
            model.learn(came, r["goals"] if "s_shots" in v else r["margin"],
                        (lines or {}).get(r["event"]), {"shots": r["shots"]})
            if skater:
                for who, _, _, goal, helped, shot, block, foul, _ in r["did"]:
                    skater.add(who, r["at"], 1.0, shot + v["w_goal"] * goal + v["w_assist"] * helped
                               + v["w_block"] * block - v["w_foul"] * foul)
            if keeper:
                for who, faced, stopped in r["saved"]:
                    keeper.add(who, r["at"], faced, stopped)
        tired = [float(g["at"] - last.get(t, -1e12) < 30 * 3600) for t in (g["home"], g["away"])]
        last[g["home"]] = last[g["away"]] = g["at"]
        factors = {"tired": tired[0] - tired[1]}
        if skater:
            told = [[skater.ask(p, cut) for p in side] for side in g["dressed"]]
            good, less = ([sum(x[i] for x in t) / len(t) for t in told] for i in (0, 1))
            factors |= {"skaters": good[0] - good[1], "fresh": less[0] - less[1]}
        if keeper:
            factors |= keeper.factors(*g["starts"], cut, 28 / SCALE)
        ask = Contest(g["event"], cut, g["season"], {"team:" + g["home"]: 1.0},
                      {"team:" + g["away"]: 1.0}, factors=factors)
        out.append(model.forecast(ask))
        waiting.append((g, ask))
    return out


ROWS = []


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    ROWS.extend(games(TUNED))


def score(v):
    try:
        told = run(ROWS, v)
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    win, three = diamond.losses(ROWS, told)
    year = np.array([int(g["season"]) for g in ROWS])
    late = year > WARM
    return float(three[late].mean()), float(win[late].mean()), {
        str(y): float(win[year == y].mean()) for y in TUNED if y > WARM}


# Warm-up seasons leave nothing to tune the home prior by, so it stays at a plain value.
TEAM = dict(noise=1.1, cap=5.0, out=1.0, stray=1.2, home=0.1, team_sd=0.2, team_drift=0.006,
            team_carry=0.6, f_tired=0.2)
SHOTS = dict(g_shots=0.05, s_shots=1.5)
SKATERS = dict(f_skaters=0.5, f_fresh=0.1, skate_half=300.0, skate_prior=20.0, w_goal=3.0,
               w_assist=2.0, w_block=0.3, w_foul=0.1)
KEEPER = dict(f_record=1.0, f_unknown=0.1, keep_half=700.0, keep_prior=1500.0)
STEPS = {"team": TEAM, "shots": TEAM | SHOTS, "skaters": TEAM | SHOTS | SKATERS,
         "keeper": TEAM | SHOTS | SKATERS | KEEPER}


def told(rows, late, more=None, lines=None):
    frozen, came = json.loads(FROZEN.read_text()), [int(g["margin"] > 0) for g in rows]
    loss = dict(more or {})
    for name in ("team", "shots", "skaters"):
        at = {e: x * frozen[name]["out"] * SCALE for e, x in (lines or {}).items()}
        p = run(rows, frozen[name], at)
        loss[name] = np.array([data.logloss(p[i].chances, came[i]) for i in late])
    rate = np.mean([g["margin"] > 0 for g in games(TUNED)])
    loss["plain"] = np.array([data.logloss((1 - rate, rate), came[i]) for i in late])
    season = np.array([rows[i]["season"] for i in late])
    week = [(None, None, None, ("nhl", rows[i]["season"], int((rows[i]["at"] / 86400 + 3) // 7)))
            for i in late]
    pairs = [("skaters", "team"), ("skaters", "shots"), ("shots", "team"), ("skaters", "plain")]
    pairs += [("skaters", k) for k in more or {}]
    return dict(games=len(late), loss={k: float(x.mean()) for k, x in loss.items()}, **{
        f"{a}_vs_{b}": dict(delta=float((loss[a] - loss[b]).mean()),
                            interval=interval(week, loss[a] - loss[b])) for a, b in pairs},
        seasons={y: float((loss["skaters"] - loss["team"])[season == y].mean())
                 for y in sorted(set(season))})


def measure():
    rows = games(LATER, data.KEY)
    body = {"2020-2027": told(rows, [i for i, g in enumerate(rows) if int(g["season"]) >= 2020])}
    known, before = priced("nhl", rows), {r["event"]: r for r in unseen.told("nhl")}
    late = [i for i, g in enumerate(rows) if g["event"] in known
            and known[g["event"]]["event"] in before]
    old = [before[known[rows[i]["event"]]["event"]] for i in late]
    more = {k: np.array([r[j] for r in old]) for k, j in (
        ("early", "early"), ("close", "close"), ("untuned", "filter"))}
    body["with prices"] = told(rows, late, more, {e: edge(r["close"]) for e, r in known.items()})
    return body


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "tune":
        path = Path(".data/climb/rink.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for name in sys.argv[2:]:
            tried = [diamond.search(STEPS[name], seed, setup=setup, score=score,
                                    fixed=("home",)) for seed in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(name, "all three", round(best[0], 5), "win", round(best[1], 5),
                  {k: round(x, 4) for k, x in best[2].items()}, flush=True)
            print("    seeds", [round(x[1][0], 5) for x in tried],
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
            path.write_text(json.dumps(kept, indent=1))
    elif what == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/rink.json").read_text())
        FROZEN.write_text(json.dumps({k: kept[k]["settings"] for k in ("team", "shots", "skaters")},
                                     indent=1, sort_keys=True) + "\n")
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W604")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name, r["games"], {k: round(x, 5) for k, x in r["loss"].items()})
            for k, x in r.items():
                if "_vs_" in k:
                    print("  ", k, round(x["delta"], 5), [round(i, 5) for i in x["interval"]])
            print("   skaters less team by season", {k: round(x, 4) for k, x in r["seasons"].items()})
    elif what == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W604 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W604 count is not reproduced")
