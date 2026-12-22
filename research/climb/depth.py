"""W608: more of what is known before a baseball game.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".

On top of the pitcher, lineup and bullpen of W603: who bats from the better side against this
starter, how long he usually lasts, how rested he and the bullpen are, the runs scored on him,
and how many balls in play a side's fielders turn into outs.
"""

import csv
import io
import json
import os
import pickle
import sys
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.baseball import FACED, SCALE, Form, batting, pitching
from statseye.record import DAY, Record
from statseye.skill import Contest, Skill

from . import data, diamond
from .diamond import number
from .extra import ROOT

HERE = Path(__file__).parent
KEPT = Path(".data/climb/depth")
TUNED, HELD, OLD = range(2014, 2025), range(1980, 1995), range(1960, 1980)
"""The first season of each only warms up. Nothing here had read a season of ``HELD``
before W612, or of ``OLD`` before W613."""


def table(name):
    with zipfile.ZipFile(ROOT / f"retrosheet/{name}.zip") as z, z.open(f"{name}.csv") as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))


def unpack():
    """Each season by itself, with what the new facts need. It prints counts only."""
    years = {*OLD, *HELD, *TUNED, *range(2008, 2014), 2025, 2026}
    hands = {}
    for r in table("allplayers"):
        hands.setdefault(r["id"], (r["bat"], r["throw"]))
    held, by = defaultdict(list), {}
    for r in table("gameinfo"):
        if r["gametype"] != "regular" or int(r["season"]) not in years or r["suspend"] or r[
                "forfeit"] or not r["hruns"] or r["hruns"] == r["vruns"]:
            continue
        at = datetime.strptime(r["date"] + "12", "%Y%m%d%H").replace(tzinfo=UTC).timestamp()
        g = by[r["gid"]] = dict(
            event=r["gid"], at=at + 3600 * number(r["number"]), season=r["season"],
            home=r["hometeam"], away=r["visteam"], margin=float(r["hruns"]) - float(r["vruns"]),
            starts=[None, None], nine=[[], []], threw=[], batted=[], runs=[], field=[[0, 0], [0, 0]])
        held[int(r["season"])].append(g)
    for r in table("pitching"):
        g = by.get(r["gid"])
        if not g or r["stattype"] != "value":
            continue
        side = 0 if r["team"] == g["home"] else 1
        if r["p_gs"] == "1":
            g["starts"][side] = r["id"]
        if met := number(r["p_bfp"]):
            walk, hit, k, hr = (number(r[c]) for c in ("p_w", "p_hbp", "p_k", "p_hr"))
            g["threw"].append((r["id"], side, r["p_gs"] == "1", met,
                               pitching(k, walk - number(r["p_iw"]), hit, hr)))
            g["runs"].append((r["id"], met, -number(r["p_r"])))
            play = met - walk - hit - k - hr
            g["field"][side][0] += play
            g["field"][side][1] += play - (number(r["p_h"]) - hr)
    for r in table("batting"):
        g = by.get(r["gid"])
        if not g or r["stattype"] != "value":
            continue
        side = 0 if r["team"] == g["home"] else 1
        if r["b_seq"] == "1" and r["b_lp"] in "123456789":
            g["nine"][side].append(r["id"])
        if up := number(r["b_pa"]):
            two, three, four = (number(r[k]) for k in ("b_d", "b_t", "b_hr"))
            g["batted"].append((r["id"], side, up, batting(
                number(r["b_h"]) - two - three - four, two, three, four,
                number(r["b_w"]) - number(r["b_iw"]) + number(r["b_hbp"]))))
    KEPT.mkdir(parents=True, exist_ok=True)
    for y, rows in sorted(held.items()):
        rows.sort(key=lambda g: (g["at"], g["event"]))
        for g in rows:  # How many of the nine bat from the other side than the pitcher throws.
            g["better"] = []
            for s in (0, 1):
                arm = hands.get(g["starts"][1 - s], ("", ""))[1]
                bats = [hands.get(p, ("", ""))[0] for p in g["nine"][s]]
                g["better"].append(sum(b == "B" or (b in "LR" and arm in "LR" and b and arm
                                                    and b != arm) for b in bats))
        (KEPT / f"{y}.pickle").write_bytes(pickle.dumps(rows))
        print(y, len(rows), "starters", sum(None not in g["starts"] for g in rows), "nines",
              sum([len(s) for s in g["nine"]] == [9, 9] for g in rows), "arms known",
              sum(hands.get(p, ("", ""))[1] in ("L", "R") for g in rows for p in g["starts"]),
              "better side", round(np.mean([b for g in rows for b in g["better"]]), 2))


def games(years, key=None):
    if not set(years) <= set(TUNED) and key != data.KEY:
        raise PermissionError("these seasons are scored once")
    return [g for y in years for g in pickle.loads((KEPT / f"{y}.pickle").read_bytes())]


class More:
    """What W603 did not know: arms and bats, length, rest, runs and fielders."""

    def __init__(self, v):
        self.v = v
        self.deep = Record(v["deep_half"], v["deep_prior"]) if "f_deep" in v else None
        self.runs = Record(v["runs_half"], v["runs_prior"]) if "f_runs" in v else None
        self.field = Record(v["field_half"], v["field_prior"]) if "f_field" in v else None
        self.began, self.used = {}, defaultdict(list)

    def add(self, g):
        for who, side, first, met, _ in g["threw"]:
            if first:
                self.began[who] = g["at"]
                if self.deep:
                    self.deep.add(who, g["at"], 1.0, met)
            else:
                self.used[(g["home"], g["away"])[side]].append((g["at"], met))
        if self.runs:
            for who, met, good in g["runs"]:
                self.runs.add(who, g["at"], met, good)
        if self.field:
            for team, (play, outs) in zip((g["home"], g["away"]), g["field"], strict=True):
                if play:
                    self.field.add(team, g["at"], play, outs)

    def factors(self, g):
        v, at, out = self.v, g["at"], {}
        teams = g["home"], g["away"]
        if "f_better" in v:
            out["better"] = (g["better"][0] - g["better"][1]) / 9
        if self.deep:
            a, b = (self.deep.ask(p, at)[0] for p in g["starts"])
            out["deep"] = (a - b) / SCALE
            off = [(at - self.began.get(p, -1e12)) / DAY for p in g["starts"]]
            out["short"] = float(off[0] < 4.5) - float(off[1] < 4.5)
            out["stale"] = float(9.5 < off[0] < 200) - float(9.5 < off[1] < 200)
            worn = []
            for t in teams:
                self.used[t] = [x for x in self.used[t] if at - x[0] < 3.5 * DAY]
                worn.append(sum(met for _, met in self.used[t]))
            out["worn"] = (worn[0] - worn[1]) / 45
        if self.runs:
            a, b = (self.runs.ask(p, at)[0] for p in g["starts"])
            out["runs"] = (a - b) * FACED
        if self.field:
            a, b = (self.field.ask(t, at)[0] for t in teams)
            out["field"] = (a - b) * 27 / SCALE
        return out


def run(rows, v, lines=None):
    model = Skill(diamond.settings(v))
    form = Form((v["half"], v["prior"]), (v["relief_half"], v["relief_prior"]),
                (v["bat_half"], v["bat_prior"]))
    more, waiting, first, out = More(v), [], 0, []
    for g in rows:
        at, day = g["at"], g["at"] // 86400
        while first < len(waiting) and waiting[first][0]["at"] // 86400 < day:
            r, came = waiting[first]
            first += 1
            model.learn(came, r["margin"], (lines or {}).get(r["event"]))
            form.add(r["at"], r["home"], r["away"],
                     [(who, side == 0, *rest) for who, side, *rest in r["threw"]],
                     [(who, up, good) for who, _, up, good in r["batted"]])
            more.add(r)
        facts = form.factors(at, g["home"], g["away"], g["starts"], g["nine"]) | more.factors(g)
        ask = Contest(g["event"], at, g["season"], {"team:" + g["home"]: 1.0},
                      {"team:" + g["away"]: 1.0}, factors=facts)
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
    late = year > TUNED[0]
    return float(three[late].mean()), float(win[late].mean()), {
        "2015-19": float(win[(year > 2014) & (year < 2020)].mean()),
        "2020-24": float(win[year >= 2020].mean())}


BASE = json.loads((HERE / "frozen12.json").read_text())["all"] | {"home": 0.09}
BETTER = dict(f_better=0.3)
REST = dict(f_deep=0.3, deep_half=300.0, deep_prior=8.0, f_short=0.05, f_stale=0.05, f_worn=0.05)
RUNS = dict(f_runs=0.5, runs_half=400.0, runs_prior=1200.0, f_field=0.5, field_half=200.0,
            field_prior=3000.0)
STEPS = {"again": BASE, "better": BASE | BETTER, "rest": BASE | BETTER | REST,
         "full": BASE | BETTER | REST | RUNS}


if __name__ == "__main__":
    if sys.argv[1] == "unpack":
        unpack()
    elif sys.argv[1] == "tune":
        path = Path(".data/climb/depth.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for name in sys.argv[2:]:
            tried = [diamond.search(STEPS[name], s, setup=setup, score=score, fixed=("home",))
                     for s in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(name, "all three", round(best[0], 5), "win", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()}, flush=True)
            print("    seeds", [round(x[1][0], 5) for x in tried],
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
            path.write_text(json.dumps(kept, indent=1))
