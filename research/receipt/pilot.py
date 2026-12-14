"""One bounded, local participation trial, using only pre-existing collector reads."""

import argparse
import fcntl
import json
import os
import time
import traceback
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pypdf

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.race.evaluate import monday
from research.race.models import ROOT as RACE
from research.race.project import SOURCE, Engine
from research.race.store import Store
from research.rotation.pilot import state
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .grade import LEADS, UNTIL, WINDOW, allowed, grade, slate, validate, weekly
from .project import models, project
from .transport import HERE, ROOT

FILE = ROOT / "trial.sqlite"


def identity(engine):
    checks = json.loads((HERE / "check.json").read_text())
    require(checks["engine"] == engine.model, "different E1 inputs")
    files = {
        name: checksum(HERE / name)
        for name in (
            "plan.md",
            "project.py",
            "grade.py",
            "pilot.py",
            "seed.py",
            "transport.py",
            "transport.json",
            "seed.json",
            "check.json",
        )
    }
    for name in (
        "research/participation/data.py",
        "research/participation/fit.py",
        "research/race/store.py",
        "src/statseye/nba_features.py",
        "src/statseye/nba_feeds.py",
    ):
        files[name] = checksum(Path(name))
    return checks["trial"], digest(canonical([files, pypdf.__version__, engine.model]))


def admissible(src, s, lead, at):
    if not src or not slate(s) or s.data["status"] != "scheduled":
        return False
    tip = instant(s.data["starts_at"])
    deadline = tip - timedelta(minutes=lead)
    return (
        src["event"] == s.event_id
        and src["teams"] == s.data["participants"]
        and instant(src["starts"]) == tip
        and allowed(instant(src["cutoff"]), instant(src["finished"]), deadline)
        and instant(src["finished"]) <= at <= deadline
    )


def issue(engine, db, a, row, trial, store, trend, s, lead, clock=now):
    if not admissible(row, s, lead, clock()):
        return False
    require(row["model"] == engine.model, "wrong upstream model")
    old = store.latest(s.event_id)
    if old and old["source"] == digest(canonical(row)):
        return False
    result = project(engine, db, row, a, trend)
    at = clock()
    if not admissible(row, s, lead, at):
        return False
    result.update(
        week=stamp(monday(instant(row["cutoff"]))),
        finished=stamp(at),
        lead=lead,
        source_finished=row["finished"],
        source_trial=trial,
        model=store.trial,
        training=trend.model.n,
    )
    validate(result, store.trial, lead)
    store.append(result)
    return True


def run(engine, db, a, src, store):
    refresh = 0
    last_week = trend = None
    while now() < UNTIL:
        pause = 45
        status = dict(
            pid=os.getpid(),
            model=store.trial,
            source_trial=src.trial,
            until=stamp(UNTIL),
            errors=[],
        )
        try:
            at = now()
            source = json.loads((RACE / "status.json").read_text())
            require(
                source["trial"] == src.trial and source["model"] == engine.model,
                "upstream trial changed",
            )
            status["source_finished"] = source["finished"]
            status["stale"] = at - instant(source["finished"]) > timedelta(seconds=150)
            view = db.view(engine.scope)
            schedules = [
                s
                for s in view.at(at, kind="schedule")
                if s.source == SOURCE and slate(s) and s.data["status"] == "scheduled"
            ]
            status.update(scheduled=len(schedules), active=0)
            for s in schedules:
                for lead in LEADS:
                    deadline = instant(s.data["starts_at"]) - timedelta(minutes=lead)
                    if not deadline - WINDOW - timedelta(seconds=60) <= at <= deadline:
                        continue
                    pause = 4
                    status["active"] += 1
                    try:
                        row = src.latest(s.event_id)
                        if not admissible(row, s, lead, now()):
                            continue
                        week = monday(instant(row["cutoff"]))
                        if week != last_week:
                            trend = weekly(
                                store,
                                db.view(engine.scope, watermark=row["watermark"]),
                                week,
                                a["trend"],
                            )
                            last_week = week
                        issue(engine, db, a, row, src.trial, store, trend, s, lead)
                    except Exception as exc:
                        status["errors"].append([s.event_id, str(exc)[:200]])
                        traceback.print_exc()
            status["issued"] = store.db.execute(
                "SELECT count(*) FROM decisions WHERE trial=?", (store.trial,)
            ).fetchone()[0]
            if pause > 4 and time.monotonic() >= refresh:
                state(ROOT / "grade.json", grade(store, view, at))
                refresh = time.monotonic() + 300
        except Exception as exc:
            status["errors"].append(["cycle", str(exc)[:200]])
            traceback.print_exc()
        if status["errors"]:
            with (ROOT / "errors.jsonl").open("a") as f:
                print(canonical(dict(status, at=stamp(now()))), file=f)
        state(ROOT / "status.json", dict(status, at=stamp(now())))
        time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))
    state(ROOT / "grade.json", grade(store, db.view(engine.scope), now()))
    state(ROOT / "status.json", dict(at=stamp(now()), model=store.trial, completed=True))


def main(record):
    engine = Engine()
    a = models(engine)
    trial, model = identity(engine)
    if not record:
        print(canonical(dict(model=model, source=trial)))
        return
    with (ROOT / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        with Reader() as db, closing(Decisions(trial)) as src, closing(Store(FILE, model)) as store:
            require(
                not store.db.execute(
                    "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
                ).fetchone(),
                "trial changed",
            )
            run(engine, db, a, src, store)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    main(parser.parse_args().record)
