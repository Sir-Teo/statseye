"""Isolated paper recorder for one Eastern slate. No orders or changes to E1."""

import json
import time
import traceback
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import epoch
from research.edge.live import Decisions, Reader, player_inputs
from research.next.experiment import indicators
from research.next.joint import design, predict
from research.next.joint import features as joint
from research.next.shadow import recent
from research.race.evaluate import facts
from research.race.models import ROOT as RACE
from research.race.project import ROLE, SOURCE, Deadline, Engine, eligible, features
from research.race.store import Store
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .export import ARTIFACT, estimate, linear
from .forecast import HERE, ROOT

START = instant("2026-12-14T05:00:00Z")
END = instant("2026-12-15T05:00:00Z")
UNTIL = END + timedelta(hours=4)
FILE = ROOT / "dec14.sqlite"


def load():
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(ARTIFACT) == pin["artifact"] and checksum(HERE / "pilot.md") == pin["pilot"],
        "unregistered pilot",
    )
    with np.load(ARTIFACT, allow_pickle=False) as saved:
        arrays = dict(saved)
    return arrays, digest(canonical(pin))


def project(a, engine, db, row):
    event = row["event"]
    at = instant(row["cutoff"])
    tip = instant(row["starts"])
    lines, idx, pmfs = player_inputs(row, db, engine, instant(row["finished"]), {})
    if not lines:
        return []
    view = db.view(engine.scope, watermark=row["watermark"])
    snap = view.snapshot(event, at, inputs_only=True)
    schedule = eligible(snap, engine.base.archived)
    frame = features.frame(
        Deadline(snap, tip - at, schedule.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    require(
        frame["feature_id"] == row["feature"] and frame["snapshot_id"] == row["snapshot"],
        "input mismatch",
    )
    _, profiles = features.inputs(frame)
    players = np.array(list(profiles))
    require(all(idx[event, p] == i for i, p in enumerate(players)), "different roster ordering")
    x = np.array([[r[k] for k in ROLE] for r in profiles.values()])
    teams = np.where(x[:, ROLE.index("home")] > 0, frame["home"], frame["away"])
    base, flags = linear(a, players, teams, np.full(len(x), tip.timestamp() - 1800), x)
    mu, sports = estimate(a, np.zeros(len(x), int), x, base, flags)
    for line in lines:
        p, s = line["player"], line["stat"]
        index = idx[event, p]
        k = int(line["line"] + 0.5)
        age = line["age"] - (epoch(row["finished"]) - at.timestamp())
        line.update(
            pid=p,
            threshold=k,
            ticker=line["key"],
            midpoint=line["mid"],
            age=age,
            cut=at.timestamp(),
            probability=float(sports[s][index, k:].sum()),
            minutes=float(mu[index, 0]),
        )
    sig = joint(lines, idx, pmfs, a["corr"])
    q = np.array([r["mid"] for r in lines])
    own = np.array([r["probability"] for r in lines])
    implied = np.array([sig.get(r["ticker"], np.nan) for r in lines])
    news = indicators(lines, recent(db, row))
    z = design(q, own, implied, news, np.array([r["stat"] for r in lines]))["revision"]
    lookup = dict(zip(a["keys"], a["lags"], strict=True))
    lag = np.array([lookup.get(r["pid"] + ":" + r["stat"], (0.0, 0.0)) for r in lines])
    forecast = predict(np.column_stack((z, lag)), q, a["market_coef"])
    return [
        dict(
            key=r["ticker"],
            stat=r["stat"],
            pid=r["pid"],
            threshold=r["threshold"],
            mid=r["mid"],
            asks=r["asks"],
            width=r["width"],
            expires=r["expires"],
            published=r["cut"] - r["age"],
            minutes=r["minutes"],
            D1=r["independent"],
            sports=r["probability"],
            corrected=float(forecast[j]),
        )
        for j, r in enumerate(lines)
    ]


def slate(s):
    return START <= instant(s.data["starts_at"]) < END and s.data["status"] not in (
        "postponed",
        "cancelled",
    )


def admissible(r, s, at):
    if r is None or not slate(s) or s.data["status"] != "scheduled":
        return False
    deadline = instant(s.data["starts_at"]) - timedelta(minutes=30)
    return (
        r["starts"] == s.data["starts_at"]
        and r["teams"] == s.data["participants"]
        and deadline - timedelta(seconds=180) <= instant(r["finished"]) <= at <= deadline
    )


def record(a, engine, db, src, dest, model, schedules):
    for event, s in schedules.items():
        if not slate(s):
            continue
        deadline = instant(s.data["starts_at"]) - timedelta(minutes=30)
        if not deadline - timedelta(seconds=180) <= now() < deadline:
            continue
        row = src.latest(event)
        if not admissible(row, s, now()):
            continue
        key = digest(canonical(row))
        old = dest.latest(event)
        if old and old["decision"] == key:
            continue
        lines = project(a, engine, db, row)
        issue = now()
        if not admissible(row, s, issue):
            continue
        dest.append(
            dict(
                event=event,
                cutoff=row["cutoff"],
                finished=stamp(issue),
                starts=row["starts"],
                watermark=row["watermark"],
                snapshot=row["snapshot"],
                model=model,
                trial=src.trial,
                decision=key,
                lines=[r for r in lines if instant(r["expires"]) > issue],
            )
        )


def match(item, row, deadline, model, trial):
    if row is None or item is None or item["decision"] != digest(canonical(row)):
        return None
    require(
        item["trial"] == trial
        and item["model"] == model
        and item["event"] == row["event"]
        and item["starts"] == row["starts"]
        and item["snapshot"] == row["snapshot"]
        and item["watermark"] == row["watermark"]
        and item["cutoff"] == row["cutoff"]
        and deadline - timedelta(seconds=180)
        <= instant(row["finished"])
        <= instant(item["finished"])
        <= deadline,
        "wrong W4 decision or clock",
    )
    return [
        r
        for r in item["lines"]
        if 0 <= r["width"] <= 0.01 + 1e-10
        and 0 <= deadline.timestamp() - r["published"] <= 120
        and deadline < instant(r["expires"])
    ]


def state(path, report):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def run():
    from .grade import grade

    a, model = load()
    engine = Engine()
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    refresh = 0
    with Reader() as db, closing(Decisions(trial)) as src, closing(Store(FILE, model)) as dest:
        while now() < UNTIL:
            pause = 60.0
            status = dict(at=stamp(now()), model=model, trial=trial, until=stamp(UNTIL))
            try:
                games, labels = facts(db.view(engine.scope), now())
                tips = [instant(s.data["starts_at"]) for s in games.values() if slate(s)]
                if any(1650 <= (t - now()).total_seconds() <= 2100 for t in tips):
                    pause = 3.0
                record(a, engine, db, src, dest, model, games)
                status.update(scheduled=len(tips), first=dest.first() and stamp(dest.first()))
                if pause > 3 and time.time() >= refresh:
                    refresh = time.time() + 300
                    report = grade(games, labels, db, src, dest, model, now())
                    state(ROOT / "grade.json", report)
            except Exception as exc:
                status["error"] = str(exc)
                traceback.print_exc()
            state(ROOT / "pilot.json", status)
            time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    run()
