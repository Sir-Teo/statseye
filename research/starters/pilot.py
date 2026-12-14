"""One-day local W53 starter trial. Upstream ledgers are read-only."""

import argparse
import fcntl
import json
import os
import threading
import time
import traceback
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from research.arena.data import checksum, require
from research.edge.live import Reader
from research.race.project import SOURCE, Engine
from research.race.store import Store
from research.receipt.grade import WINDOW, allowed
from research.redistribution.grade import check
from research.rotation.pilot import slate, state
from research.stints.live import setup
from research.stints.pilot import UNTIL, Anchor, models
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .audit import HERE, ROOT
from .grade import LEAD, derive, grade
from .injuries import monitor

LEDGER = ROOT / "dec14.sqlite"


def identity(engine, a):
    _, anchor, upstream = models(engine, a)
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(HERE / "pilot.md") == pin["pilot"] and pin["fit"]["through"] < pin["fit"]["first"],
        "pilot drift",
    )
    files = {
        k: checksum(HERE / k)
        for k in (
            "audit.py",
            "roles.py",
            "project.py",
            "export.json",
            "grade.py",
            "pilot.py",
            "pilot.md",
            "injuries.py",
        )
    }
    for f in ("src/statseye/roster.py", "src/statseye/nba_feeds.py", "research/race/store.py"):
        files[f] = checksum(Path(f))
    return anchor, digest(canonical([files, upstream])), pin["fit"]["coef"]


def admissible(s, old, at):
    if (
        not old
        or not slate(s)
        or s.data["status"] != "scheduled"
        or not s.event_id.startswith("002")
    ):
        return False
    return (
        old["event"] == s.event_id
        and old["teams"] == s.data["participants"]
        and old["starts"] == s.data["starts_at"]
        and instant(old["finished"]) <= at
        and allowed(instant(old["cutoff"]), at, instant(old["starts"]) - LEAD)
    )


def issue(s, src, store, a, coef, clock=now):
    old = src.latest(s.event_id)
    if not admissible(s, old, clock()):
        return False
    key = digest(canonical(old))
    last = store.latest(s.event_id)
    if last and last["source"] == key:
        return False
    check(old, s, src.trial)
    estimates = derive(a, coef, old)
    finished = clock()
    if not admissible(s, old, finished):
        return False
    result = {k: old[k] for k in ("starts", "teams", "event", "cutoff", "snapshot", "watermark")}
    result.update(
        model=store.trial,
        source=key,
        source_trial=src.trial,
        source_finished=old["finished"],
        finished=stamp(finished),
        lines=[],
        **estimates,
    )
    store.append(result)
    return True


def schedules(view, at):
    return [
        s
        for s in view.at(at, kind="schedule")
        if s.source == SOURCE
        and s.event_id.startswith("002")
        and slate(s)
        and s.data["status"] == "scheduled"
    ]


def record(db, scope, src, store, a, coef):
    refresh = 0.0
    while now() < UNTIL:
        status = dict(
            pid=os.getpid(), model=store.trial, anchor=src.trial, until=stamp(UNTIL), errors=[]
        )
        pause = 45
        try:
            at = now()
            view = db.view(scope)
            games = schedules(view, at)
            status["scheduled"] = len(games)
            for s in games:
                deadline = instant(s.data["starts_at"]) - LEAD
                if deadline - WINDOW - timedelta(seconds=60) <= at <= deadline:
                    pause = 2
                    try:
                        issue(s, src, store, a, coef)
                    except Exception as exc:
                        status["errors"].append([s.event_id, str(exc)[:220]])
                        traceback.print_exc()
            status["issued"] = store.db.execute(
                "SELECT count(*) FROM decisions WHERE trial=?", (store.trial,)
            ).fetchone()[0]
            if pause > 2 and time.monotonic() >= refresh:
                state(ROOT / "grade.json", grade(view, store, src, a, coef, at))
                refresh = time.monotonic() + 300
        except Exception as exc:
            status["errors"].append(["cycle", str(exc)[:220]])
            traceback.print_exc()
        state(ROOT / "status.json", dict(status, at=stamp(now())))
        time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))
    state(ROOT / "grade.json", grade(db.view(scope), store, src, a, coef, now()))
    state(ROOT / "status.json", dict(model=store.trial, completed=True, at=stamp(now())))


def run(write):
    engine = Engine()
    with Reader() as db:
        a = setup(engine, db)
        anchor, model, coef = identity(engine, a)
        if not write:
            print(canonical(dict(model=model, anchor=anchor, until=stamp(UNTIL))))
            return
        require(now() < UNTIL, "expired pilot")
        with (
            (ROOT / "pilot.lock").open("a") as lock,
            closing(Anchor(anchor)) as src,
            closing(Store(LEDGER, model)) as store,
        ):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(
                not store.db.execute(
                    "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
                ).fetchone(),
                "trial drift",
            )
            tips = [instant(s.data["starts_at"]) for s in schedules(db.view(engine.scope), now())]
            stop = threading.Event()
            thread = threading.Thread(
                target=monitor, args=(stop, max(tips, default=now())), daemon=True
            )
            thread.start()
            try:
                record(db, engine.scope, src, store, a, coef)
            finally:
                stop.set()
                thread.join(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
