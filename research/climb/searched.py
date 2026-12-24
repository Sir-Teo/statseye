"""W674: settings of races looked for at the bottom of a bowl laid through all that was tried. See plan71.md.

    python -m research.climb.searched counts
    python -m research.climb.searched freeze
    python -m research.climb.searched score     # once
    python -m research.climb.searched verify
"""

import csv
import json
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import cache
from pathlib import Path
from time import perf_counter

import numpy as np

from statseye import race
from statseye.race import Race, Ran

from .newcomers import ROOT
from .races import AFTER, DAY, FEWEST, KINDS, Elo, _seen, misses
from .relations import resampled, told
from .shown import _day
from .stepwise import least

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen71.json", HERE / "results79.json"
NAMES = {"trotting": "TROT_ATTELE", "trotting, ridden": "TROT_MONTE", "flat": "PLAT", "over jumps": "OBSTACLE"}
SIZES, WINDOWS, BEFORE = (100, 300, 1000), 10, "2018"
"""Races from 2018 on are left for later tests."""
WAYS = ("the new search", "the old search", "elo tuned on the past", "one strength, no more")
NEW = race._least


@cache
def _file():
    held, who = {}, defaultdict(list)
    with (ROOT / "frhorses/courses.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["date"] < BEFORE:
                held[r["raceKey"]] = r
    with (ROOT / "frhorses/participants.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["raceKey"] in held and r["statut"] == "PARTANT" and r["incident"] != "NON_PARTANT":
                who[r["raceKey"]].append(r)
    return held, who


@cache
def races(name):
    """Who was put out, fell, was stopped or ran off dropped out. Who finished behind those listed is behind them, and all such are alike.
    With each horse go its rider or driver and its trainer. All of a day are out the next day."""
    held, who = _file()
    out = []
    for key, r in held.items():
        order = json.loads(r["ordreArrivee"] or "[]")
        if r["specialite"] != NAMES[name] or not order:
            continue
        listed = {n: i + 1 for i, g in enumerate(order) for n in g}
        entries, places = {}, {}
        for x in who[key]:
            n = x["nom"]
            entries[n] = [f"{k}:{x[c]}" for k, c in (("rider", "driver"), ("trainer", "entraineur")) if x[c]]
            if int(x["numPmu"]) in listed:
                places[n] = listed[int(x["numPmu"])]
            elif not x["incident"]:
                places[n] = 1000
        if len(places) >= FEWEST and min(places.values()) == 1:
            at = datetime.fromisoformat(r["heureDepart"]).timestamp()
            out.append(Ran(Race(key, at, key[:4], entries, {}, r["discipline"] if name == "over jumps" else ""), places, max(at + 3600, _day(key[:10]) + DAY)))
    return sorted(out, key=lambda r: (r.race.at, r.race.event))


def jobs():
    out, rng = [], np.random.default_rng(674)
    for name in NAMES:
        for size in SIZES:
            room = len(races(name)) - size - AFTER
            out += [(name, size, int(room * (i + rng.random()) / WINDOWS)) for i in range(WINDOWS)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at = job
    some = races(name)[at:at + size + AFTER]
    rest, begun = some[size:], some[size].race.at
    past, late = [r for r in some[:size] if r.ready <= begun], sorted((r for r in some if r.ready > begun), key=lambda r: (r.ready, r.race.event))
    out, took = [], []
    for way in WAYS:
        race._least = least if way == WAYS[1] else NEW
        start, given = perf_counter(), [_seen(r, way) for r in past]
        model = Elo(given) if way == WAYS[2] else race.fit(given).model()
        took.append(perf_counter() - start)
        first, rows = 0, []
        for r in rest:
            while first < len(late) and late[first].ready <= r.race.at:
                model.learn(_seen(late[first], way))
                first += 1
            f = model.forecast(_seen(r, way).race)
            most = max(f.win.values())
            rows.append((*misses(f, r), most, float(np.mean([r.places.get(n) == 1 for n, v in f.win.items() if v > most - 1e-9]))))
        out.append(np.array(rows))
    return job, np.hstack(out), [(int(r.race.at / DAY / 365.25), int((r.race.at / DAY + 3) // 7)) for r in rest], took


def measure():
    with ProcessPoolExecutor(14) as ran:
        got = sorted(ran.map(one, sorted(jobs(), key=lambda j: -j[1])), key=lambda g: (list(NAMES).index(g[0][0]), g[0][1:]))
    for s in SIZES:
        print(s, "past races, seconds to fit:", dict(zip(WAYS, np.mean([g[3] for g in got if g[0][1] == s], 0).round(2).tolist(), strict=True)))
    body, wide = {}, len(KINDS) + 2
    for old, beside in enumerate(WAYS[1:], 1):
        for k, kind in enumerate(KINDS):
            for sized, sizes in (("all sizes", SIZES), *((f"{s} races", (s,)) for s in SIZES)):
                by = {n: resampled([(j, [x[:, old * wide + k], x[:, k]], w) for j, x, w, _ in got if j[0] == n and j[1] in sizes], 1, 0, sizes, seed=674) for n in NAMES}
                body[f"{kind}, beside {beside}, {sized}"] = {n: told(*v) for n, v in by.items()} | {
                    "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    for n in NAMES:
        x = np.vstack([x for j, x, _, _ in got if j[0] == n])
        body[f"levels, {n}"] = {w: dict(zip((*KINDS, "chance of the favourite", "favourite won"), x[:, i * wide:(i + 1) * wide].mean(0).tolist(), strict=True)) for i, w in enumerate(WAYS)}
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = races(k)
            print(f"{k:18}{len(some):6} races, {np.mean([len(r.race.entries) for r in some]):5.1f} in each, {1 - sum(len(r.places) for r in some) / sum(len(r.race.entries) for r in some):.3f} out,"
                  f" {len({n for r in some for n in r.race.entries}):6} horses, {dict(Counter(r.race.on for r in some))}, {race.doubts(some[:3000])}")
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(jobs()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W674")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(jobs()))
        RESULT.write_text(json.dumps(measure(), indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W674 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W674 count is not reproduced")
