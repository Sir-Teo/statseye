"""Synchronized paper observations. Never send orders or recreate missed forecasts."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import Counter
from contextlib import closing

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import epoch, read_db
from research.edge.execution import fee
from research.execution.live import fetch, read
from research.flow.archive import OFFSETS
from research.flow.features import LEADS
from statseye.core import canonical, digest, instant

from .later import one
from .meta import HERE, ROOT

FOLDER = ROOT / "paper"
END = instant("2026-12-15T05:00:00Z").timestamp()
DECISIONS = tuple(int(t) for t in LEADS)


def identity():
    files = [
        HERE / v
        for v in ("pilot.md", "paper.py", "later.py", "ladder.py", "freeze.py", "frozen.json")
    ]
    files.extend(
        [
            HERE.parent / path
            for path in (
                "edge/execution.py",
                "execution/live.py",
                "next/depth.py",
                "flow/features.py",
                "flow/archive.py",
            )
        ]
    )
    return dict(
        slate=checksum(ROOT / "slate.json"),
        code={str(k.relative_to(HERE.parent)): checksum(k) for k in files},
    )


def load():
    lock = json.loads((HERE / "pilot.json").read_text())
    require(lock == identity(), "frozen trial drift")
    slate = json.loads((ROOT / "slate.json").read_text())
    require(
        slate["model"] == checksum(HERE / "frozen.json")
        and slate["pilot"] == checksum(HERE / "pilot.md"),
        "wrong model or protocol",
    )
    model = json.loads((HERE / "frozen.json").read_text())["models"]["0"]
    return digest(canonical(lock)), slate["games"], model


def requests(trial, games):
    slots = []
    for event, g in games.items():
        for lead in range(85, 4, -1):
            spec = dict(
                event=event,
                trial=trial,
                tip=g["tip"],
                lead=lead,
                keys=[k["key"] for k in g["contracts"]],
                target=g["tip"] - 60 * lead,
                mark=False,
            )
            slots.append(spec)
            if lead in DECISIONS:
                slots.append(dict(spec, target=spec["target"] + 330, mark=True))
    return sorted(slots, key=lambda r: (r["target"], r["event"]))


def top(book, reverse):
    if not book or not all(book) or any(ladder[0][1] < 1 for ladder in book):
        return None
    a, b = book[0][0][0], book[1][0][0]
    return [b, a] if reverse else [a, b]


def observe(spec, g, folder):
    status, books, lag = read(spec, folder)
    if status != "observed":
        return dict(status=status, offers={})
    key = digest(canonical(spec))
    record = json.loads((folder / (key + ".json")).read_text())
    when = spec["target"] + lag
    offers = {}
    for row in g["contracts"]:
        k = row["key"]
        pair = top(books.get(k), row["reverse"])
        if pair is not None:
            offers[k] = pair
    return dict(status=status, at=when, source=record["source"], sha=record["sha"], offers=offers)


def generate(g, history, lead, model):
    """Use exact slots only. Unusable books explicitly clear previous quotes."""
    contracts = g["contracts"]
    n = len(contracts)
    b = np.full((1, n, len(OFFSETS), 5), np.nan)
    b[..., 4] = 0
    for lag in (0, 1, 5, 10):
        i = 30 - lead - lag - int(OFFSETS[0])
        b[:, :, i, 4] = 1
        obs = history.get(lead + lag, {}).get("offers", {})
        for j, c in enumerate(contracts):
            if c["key"] in obs:
                b[0, j, i, :2] = obs[c["key"]]
    d = dict(
        spread=b[:, :-2],
        winner=b[:, -2:],
        win=np.array([np.nan]),
        paid=np.full((1, n - 2), np.nan),
        level=np.array([[k["level"] for k in contracts[:-2]]]),
        date=np.array([g["date"]]),
        cut=np.array([g["tip"] - 1800]),
    )
    pred = one(d, lead, 0, model)
    return {contracts[i]["key"]: v for i, v in pred.items()}


def current(event, g, at):
    with closing(read_db()) as db:
        row = db.execute(
            """SELECT batch,body,available FROM facts WHERE event=? AND source='nba-observed-v1'
                          AND kind='schedule' ORDER BY revision DESC LIMIT 1""",
            (event,),
        ).fetchone()
    if not row or epoch(row[2]) > at:
        return None
    v = json.loads(row[1])["value"]
    if (
        not v
        or v["participants"] != g["teams"]
        or epoch(v["starts_at"]) != g["tip"]
        or v["status"] != "scheduled"
    ):
        return None
    return dict(batch=row[0], sha=digest(row[1]), at=row[2])


def payload(g, history, lead, model):
    return dict(
        inputs=digest(canonical([history.get(lead + lag) for lag in (0, 1, 5, 10)])),
        forecasts=generate(g, history, lead, model),
    )


def issue(spec, g, history, model, folder):
    k = digest(canonical(spec))
    if (folder / (k + ".attempt")).exists():
        return "already_attempted"
    fetch(spec, folder)
    obs = observe(spec, g, folder)
    lead = spec["lead"]
    if spec["mark"]:
        return "target_" + obs["status"]
    if obs["status"] != "missed":
        history[lead] = obs
    if obs["status"] != "observed" or lead not in DECISIONS:
        return obs["status"]
    sched = current(spec["event"], g, time.time())
    if sched is None:
        return "schedule_mismatch"
    data = payload(g, history, lead, model)
    issued = time.time()
    if not obs["at"] <= issued < min(obs["at"] + 5, g["tip"]):
        return "late"
    with (folder / (k + ".issued")).open("x") as f:
        print(canonical(dict(data, schedule=sched, issued=issued)), file=f)
    return "issued"


def restore(slots, games, folder):
    histories = {k: {} for k in games}
    for spec in slots:
        if spec["mark"]:
            continue
        if (folder / (digest(canonical(spec)) + ".attempt")).exists():
            event = spec["event"]
            histories[event][spec["lead"]] = observe(spec, games[event], folder)
    return histories


def publish(name, row):
    path = FOLDER / (name + ".json")
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(row, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temp.replace(path)


def watch():
    trial, games, model = load()
    slots = requests(trial, games)
    FOLDER.mkdir(exist_ok=True, parents=True)
    with (FOLDER / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        histories = restore(slots, games, FOLDER)
        counts = Counter()
        for spec in slots:
            target = spec["target"]
            while time.time() < target + 0.25:
                t = time.time()
                publish(
                    "status",
                    dict(
                        at=t,
                        pid=os.getpid(),
                        games=len(games),
                        trial=trial,
                        next=target,
                        until=END,
                        counts=counts,
                    ),
                )
                time.sleep(max(0, min(60, target + 0.25 - time.time())))
            if time.time() > min(END, target + 20):
                counts["elapsed"] += 1
                continue
            event = spec["event"]
            try:
                result = issue(spec, games[event], histories[event], model, FOLDER)
                counts[result] += 1
            except Exception:
                traceback.print_exc()
                counts["error"] += 1
        publish("grade", replay(trial, games, model, FOLDER))
        publish("status", dict(at=time.time(), completed=True, trial=trial, counts=counts))


def midpoint(asks):
    return (1 + asks[0] - asks[1]) / 2


def available(obs, issued, lo, hi, tip):
    return (
        obs
        and obs["status"] == "observed"
        and issued + lo <= obs["source"] <= obs["at"] <= issued + hi
        and obs["at"] < tip
    )


def grade(issued, history, marks, tip):
    rows = []
    trade = None
    for lead, r in sorted(issued.items(), reverse=True):
        ts = r["issued"]
        target = marks.get(lead)
        offers = target["offers"] if available(target, ts, 300, 350, tip) else {}
        choices = []
        for k, p in r["forecasts"].items():
            asks = history[lead]["offers"][k]
            require(abs(midpoint(asks) - p["carry"]) < 1e-12, "anchor mismatch")
            rows.append(
                dict(
                    tight=sum(asks) <= 1.010000001,
                    p=p,
                    y=midpoint(offers[k]) if k in offers else None,
                )
            )
            if trade is not None:
                continue
            for side, a in enumerate(asks):
                v = (1 - p["linked"] if side else p["linked"]) - a - fee(a)
                if v >= 0.01 - 1e-10:
                    choices.append((-float(v), k, side, a))
        if not choices:
            continue
        _, k, side, limit = min(choices)
        trade = dict(lead=lead, key=k, side=side, limit=limit, status="missing_entry")
        entry = history.get(lead - 2)
        if not available(entry, ts, 90, 140, tip) or k not in entry["offers"]:
            continue
        px = entry["offers"][k][side]
        if px > limit + 1e-9:
            trade["status"] = "worse"
            continue
        trade.update(status="missing_exit", price=px)
        if k in offers:
            opp = offers[k][1 - side]
            trade.update(status="exited", net=float(1 - opp - fee(opp) - px - fee(px)))
    return rows, trade


def summary(rows):
    use = [r for r in rows if r["y"] is not None]
    scores = (
        {k: float(np.mean([((r["p"][k] - r["y"]) * 100) ** 2 for r in use])) for k in use[0]["p"]}
        if use
        else {}
    )
    return dict(issued=len(rows), graded=len(use), missing=len(rows) - len(use), mse=scores)


def replay(trial, games, model, folder, clock=time.time):
    slots = requests(trial, games)
    at = clock()
    hist = {k: {} for k in games}
    marks = {k: {} for k in games}
    issued = {k: {} for k in games}
    counts = Counter()
    expected = set()
    with closing(read_db()) as db:
        for spec in slots:
            k = digest(canonical(spec))
            expected.add(k)
            if spec["target"] > at:
                counts["upcoming"] += 1
                continue
            event = spec["event"]
            g = games[event]
            lead = spec["lead"]
            obs = observe(spec, g, folder)
            counts[obs["status"]] += 1
            if obs["status"] != "missed":
                (marks if spec["mark"] else hist)[event][lead] = obs
            path = folder / (k + ".issued")
            if not path.exists():
                continue
            r = json.loads(path.read_text())
            pin = r["schedule"]
            schedule = db.execute(
                """SELECT body,available FROM facts WHERE event=? AND batch=?
                       AND kind='schedule' AND source='nba-observed-v1'""",
                (event, pin["batch"]),
            ).fetchone()
            require(
                schedule
                and digest(schedule[0]) == pin["sha"]
                and schedule[1] == pin["at"]
                and epoch(pin["at"]) <= r["issued"],
                "invalid schedule",
            )
            v = json.loads(schedule[0])["value"]
            require(
                v["participants"] == g["teams"]
                and v["status"] == "scheduled"
                and epoch(v["starts_at"]) == g["tip"],
                "schedule drift",
            )
            require(
                not spec["mark"]
                and lead in DECISIONS
                and obs["status"] == "observed"
                and obs["at"] <= r["issued"] < min(g["tip"], obs["at"] + 5)
                and lead not in issued[event],
                "late or duplicate",
            )
            check = payload(g, hist[event], lead, model)
            require(
                canonical(r) == canonical(dict(check, schedule=pin, issued=r["issued"])),
                "forecast drift",
            )
            issued[event][lead] = r
    require(
        all(p.stem in expected for ext in ("*.attempt", "*.issued") for p in folder.glob(ext)),
        "foreign record",
    )
    totals = []
    by_game = {}
    for event, g in games.items():
        rows, trade = grade(issued[event], hist[event], marks[event], g["tip"])
        totals.extend(rows)
        by_game[event] = dict(decisions=len(issued[event]), trade=trade, **summary(rows))
    return dict(
        at=at,
        trial=trial,
        slots=len(slots),
        counts=counts,
        games=by_game,
        all=summary(totals),
        tight=summary([r for r in totals if r["tight"]]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true")
    if parser.parse_args().watch:
        watch()
    else:
        print(json.dumps(replay(*load(), FOLDER), indent=2, allow_nan=False))
