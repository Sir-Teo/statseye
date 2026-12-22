"""W603: baseball from Retrosheet alone, with the pitcher, the lineup and the bullpen.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".

Each player's own record before the game is kept with ``statseye.record``. A day's games are
forecast from the results of earlier days only.
"""

import csv
import io
import json
import os
import pickle
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.presets import untuned
from statseye.record import Record, pitching
from statseye.refresh import edge
from statseye.skill import Contest, Kind, Settings, Skill

from . import data, unseen
from .blend import interval
from .extra import ROOT

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen12.json", HERE / "results14.json"
KEPT = Path(".data/climb/retrosheet")
TUNED = range(2014, 2025)
"""The first season only warms up. So does all before 2025 in ``AFTER``."""
BEFORE, AFTER = range(1995, 2010), range(2020, 2027)
SCALE = 4.4
FACED, SENT = 22.0 / SCALE, 38.0 / SCALE
RELIEF = 15.0 / SCALE
"""Batters a starter meets, a side sends up, and a bullpen meets, over the scale."""


def number(text):
    return int(text) if text else 0


def batting(r):
    """Runs a batter's own work is worth, by the usual linear weights."""
    b1 = number(r["b_h"]) - number(r["b_d"]) - number(r["b_t"]) - number(r["b_hr"])
    free = number(r["b_w"]) - number(r["b_iw"]) + number(r["b_hbp"])
    return (0.55 * free + 0.7 * b1 + 1.0 * number(r["b_d"]) + 1.27 * number(r["b_t"])
            + 1.65 * number(r["b_hr"]))


def unpack(first=1995, last=2026):
    """Read the three files once and keep each season by itself. It prints counts only."""
    def rows(name):
        with zipfile.ZipFile(ROOT / f"retrosheet/{name}.zip") as z, z.open(f"{name}.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace")):
                if r["gametype"] == "regular" and first <= int(r["date"][:4]) <= last:
                    yield r

    years, by = defaultdict(list), {}
    for r in rows("gameinfo"):
        if r["suspend"] or r["forfeit"] or not r["hruns"] or r["hruns"] == r["vruns"]:
            continue
        at = datetime.strptime(r["date"] + "12", "%Y%m%d%H").replace(tzinfo=UTC).timestamp()
        g = by[r["gid"]] = dict(
            event=r["gid"], at=at + 3600 * number(r["number"]), season=r["season"],
            home=r["hometeam"], away=r["visteam"], margin=float(r["hruns"]) - float(r["vruns"]),
            starts=[None, None], nine=[[], []], threw=[], batted=[])
        years[int(r["season"])].append(g)
    for r in rows("pitching"):
        g = by.get(r["gid"])
        if g and r["stattype"] == "value":
            side = 0 if r["team"] == g["home"] else 1
            if r["p_gs"] == "1":
                g["starts"][side] = r["id"]
            if met := number(r["p_bfp"]):
                g["threw"].append((r["id"], side, r["p_gs"] == "1", met, pitching(
                    number(r["p_k"]), number(r["p_w"]) - number(r["p_iw"]), number(r["p_hbp"]),
                    number(r["p_hr"]))))
    for r in rows("batting"):
        g = by.get(r["gid"])
        if g and r["stattype"] == "value":
            side = 0 if r["team"] == g["home"] else 1
            if r["b_seq"] == "1" and r["b_lp"] in "123456789":
                g["nine"][side].append(r["id"])
            if up := number(r["b_pa"]):
                g["batted"].append((r["id"], side, up, batting(r)))
    KEPT.mkdir(parents=True, exist_ok=True)
    for y, held in sorted(years.items()):
        held.sort(key=lambda g: (g["at"], g["event"]))
        (KEPT / f"{y}.pickle").write_bytes(pickle.dumps(held))
        print(y, len(held), "both starters", sum(None not in g["starts"] for g in held),
              "both nines", sum([len(s) for s in g["nine"]] == [9, 9] for g in held))


def games(years, key=None):
    if not set(years) <= set(TUNED) and key != data.KEY:
        raise PermissionError("these seasons are scored once")
    return [g for y in years for g in pickle.loads((KEPT / f"{y}.pickle").read_bytes())]


def settings(v):
    return Settings(
        scale=SCALE, noise=v["noise"], line=untuned(SCALE).line, cap=v["cap"], out=v["out"],
        stray=v["stray"], home=v["home"], home_sd=0.05, home_drift=0.001,
        kinds={"team": Kind(v["team_sd"], v["team_drift"], v["team_carry"])},
        factors={k[2:]: x for k, x in v.items() if k.startswith("f_")},
        measures={"batted": (v["g_batted"], v["s_batted"])} if "s_batted" in v else {})


def run(rows, v, lines=None):
    model = Skill(settings(v))
    starter = "f_record" in v and Record(v["half"], v["prior"])
    relief = "f_relief" in v and Record(v["relief_half"], v["relief_prior"])
    hitter = "f_lineup" in v and Record(v["bat_half"], v["bat_prior"])
    waiting, out = [], []
    for g in rows:
        day = g["at"] // 86400
        while waiting and waiting[0][0]["at"] // 86400 < day:
            r, came = waiting.pop(0)
            at, sides = r["at"], (r["home"], r["away"])
            hit = sum(x * (1 - 2 * s) for _, s, _, x in r["batted"])
            model.learn(came, r["margin"], (lines or {}).get(r["event"]), {"batted": hit})
            for who, side, first, met, good in r["threw"]:
                if starter:
                    starter.add(who, at, met, good)
                if relief and not first:
                    relief.add(sides[side], at, met, good)
            if hitter:
                for who, _, up, good in r["batted"]:
                    hitter.add(who, at, up, good)
        factors, at = {}, g["at"]
        if starter:
            factors |= starter.factors(*g["starts"], at, FACED)
        if relief:
            factors["relief"] = relief.factors(g["home"], g["away"], at, RELIEF)["record"]
        if hitter:
            told = [[hitter.ask(p, at) for p in side] for side in g["nine"]]
            if all(told):
                good, less = ([sum(x[i] for x in t) / len(t) for t in told] for i in (0, 1))
                factors |= {"lineup": (good[0] - good[1]) * SENT, "fresh": less[0] - less[1]}
        ask = Contest(g["event"], at, g["season"], {"team:" + g["home"]: 1.0},
                      {"team:" + g["away"]: 1.0}, factors=factors)
        out.append(model.forecast(ask))
        waiting.append((g, ask))
    return out


ROWS = []


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    ROWS.extend(games(TUNED))


def losses(rows, told):
    lose = lambda p, y: -np.log(np.clip(p if y else 1 - p, 1e-9, 1))  # noqa: E731
    win = np.array([lose(f.home, g["margin"] > 0) for g, f in zip(rows, told, strict=True)])
    far = np.array([sum(lose(f.above(x), g["margin"] > x) for x in (-1.5, 1.5))
                    for g, f in zip(rows, told, strict=True)])
    return win, (win + far) / 3


def score(v):
    try:
        told = run(ROWS, v)
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    win, three = losses(ROWS, told)
    year = np.array([int(g["season"]) for g in ROWS])
    late = year > TUNED[0]
    return float(three[late].mean()), float(win[late].mean()), {
        str(y): float(win[year == y].mean()) for y in TUNED[1:]}


TEAM = dict(noise=1.2, cap=3.0, out=0.96, stray=0.83, home=0.06, team_sd=0.2, team_drift=0.007,
            team_carry=0.8)
PITCHER = dict(f_record=1.0, f_unknown=0.1, half=1000.0, prior=400.0)
REST = dict(f_relief=1.0, relief_half=300.0, relief_prior=1500.0, f_lineup=1.0, f_fresh=0.1,
            bat_half=700.0, bat_prior=250.0)
PLAY = dict(g_batted=0.2, s_batted=1.2)
STEPS = {"team": TEAM, "pitcher": TEAM | PITCHER, "all": TEAM | PITCHER | REST,
         "play": TEAM | PITCHER | REST | PLAY}


def search(start, seed, rounds=45, workers=18):
    rng, step, dry, free = np.random.default_rng(seed), 0.35, 0, list(start)
    with ProcessPoolExecutor(workers, initializer=setup) as pool:
        at, best = dict(start), next(iter(pool.map(score, [start])))
        for _ in range(rounds):
            tries = []
            for _ in range(workers):
                v = dict(at)
                for k in rng.choice(free, size=rng.integers(1, 4), replace=False):
                    if k.endswith("_carry"):
                        v[k] = float(np.clip(v[k] + rng.normal(0, step / 2), 0, 1))
                    elif k == "home":
                        v[k] = float(v[k] + rng.normal(0, step * 0.2))
                    else:
                        v[k] = float(v[k] * np.exp(rng.normal(0, step)))
                tries.append(v)
            got = list(pool.map(score, tries))
            i = min(range(len(got)), key=lambda j: got[j][0])
            if got[i][0] < best[0] - 1e-7:
                best, at, dry = got[i], tries[i], 0
            else:
                dry, step = dry + 1, max(0.04, step * 0.85)
            if dry > 12:
                break
    return at, best


def told(rows, late, sport, more=None, lines=None):
    """Losses on the winner of the games in ``late``, and the differences that count."""
    frozen = json.loads(FROZEN.read_text())
    came = [int(g["margin"] > 0) for g in rows]
    loss = dict(more or {})
    for name in ("team", "pitcher", "all"):
        at = {e: x * frozen[name]["out"] * SCALE for e, x in (lines or {}).items()}
        p = run(rows, frozen[name], at)
        loss[name] = np.array([data.logloss(p[i].chances, came[i]) for i in late])
    rate = np.mean([g["margin"] > 0 for g in games(TUNED)])
    loss["plain"] = np.array([data.logloss((1 - rate, rate), came[i]) for i in late])
    week = [(None, None, None, (sport, rows[i]["season"], int((rows[i]["at"] / 86400 + 3) // 7)))
            for i in late]
    pairs = [("all", "team"), ("all", "pitcher"), ("pitcher", "team"), ("all", "plain")]
    pairs += [("all", k) for k in more or {}]
    return dict(games=len(late), loss={k: float(x.mean()) for k, x in loss.items()}, **{
        f"{a}_vs_{b}": dict(delta=float((loss[a] - loss[b]).mean()),
                            interval=interval(week, loss[a] - loss[b])) for a, b in pairs}, seasons={
        y: float((loss["all"] - loss["team"])[[rows[i]["season"] == y for i in late]].mean())
        for y in sorted({rows[i]["season"] for i in late})})


def priced(rows):
    """The 2025 games of the W600 price file, by date, score and teams."""
    votes, found = defaultdict(int), {}
    by = defaultdict(list)
    for g in rows:
        if g["season"] == "2025":
            by[g["margin"]].append(g)
    near = []
    for r in unseen.games("mlb"):
        close = [g for g in by[r["margin"]] if -12 < (r["at"] - g["at"]) / 3600 < 20]
        near.append((r, close))
        for g in close:
            votes[r["home"], g["home"]] += 1
            votes[r["away"], g["away"]] += 1
    team = {}
    for (name, t), _ in sorted(votes.items(), key=lambda x: (-x[1], x[0])):
        if name not in team and t not in team.values():
            team[name] = t
    for r, close in near:
        same = [g for g in close if (g["home"], g["away"]) == (team[r["home"]], team[r["away"]])]
        if len(same) == 1:
            found.setdefault(same[0]["event"], r)
    return found


def measure():
    body = {}
    rows = games(BEFORE, data.KEY)
    body["1996-2009"] = told(rows, [i for i, g in enumerate(rows) if g["season"] != "1995"], "a")
    rows = games(AFTER, data.KEY)
    body["2026"] = told(rows, [i for i, g in enumerate(rows) if g["season"] == "2026"], "b")
    known = priced(rows)
    before = {r["event"]: r for r in unseen.told("mlb")}
    rows = [g for g in rows if g["season"] != "2026"]
    late = [i for i, g in enumerate(rows) if g["event"] in known
            and known[g["event"]]["event"] in before]
    old = [before[known[rows[i]["event"]]["event"]] for i in late]
    more = {k: np.array([r[k] for r in old]) for k in ("early", "close")}
    more["untuned"] = np.array([r["filter"] for r in old])
    body["2025 with prices"] = told(rows, late, "c", more, {
        e: edge(r["close"]) for e, r in known.items()})
    return body


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "unpack":
        unpack()
    elif what == "tune":
        path = Path(".data/climb/diamond.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for name in sys.argv[2:]:
            tried = [search(STEPS[name], seed) for seed in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(name, "all three", round(best[0], 5), "win", round(best[1], 5),
                  {k: round(x, 4) for k, x in best[2].items()}, flush=True)
            print("    seeds", [round(x[1][0], 5) for x in tried], {k: round(x, 3) for k, x in v.items()},
                  flush=True)
            path.write_text(json.dumps(kept, indent=1))
    elif what == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/diamond.json").read_text())
        FROZEN.write_text(json.dumps({k: kept[k]["settings"] for k in ("team", "pitcher", "all")},
                                     indent=1, sort_keys=True) + "\n")
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W603")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name, r["games"], {k: round(x, 5) for k, x in r["loss"].items()})
            for k, x in r.items():
                if "_vs_" in k:
                    print("  ", k, round(x["delta"], 5), [round(i, 5) for i in x["interval"]])
            print("   all less team by season", {k: round(x, 4) for k, x in r["seasons"].items()})
    elif what == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W603 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W603 count is not reproduced")
