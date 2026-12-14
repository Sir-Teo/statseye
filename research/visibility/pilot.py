"""Bounded, separate paper recorder. Only public market data is requested."""

import argparse
import fcntl
import os
import time
import traceback
from collections import Counter
from contextlib import ExitStack, closing
from datetime import timedelta

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.execution import live as depth
from research.race.evaluate import facts
from research.race.project import Engine
from research.race.store import Store
from research.redistribution.pilot import LEDGER as EARLY
from research.rotation.pilot import FILE as CONTROL
from research.rotation.pilot import slate, state
from research.stints.pilot import LEDGER as LATE
from research.stints.pilot import UNTIL
from statseye.core import instant, stamp
from statseye.prospective import now

from .archive import ROOT
from .grade import FOLDER, batches, evaluate
from .ledger import LEDGER, ReadOnly, choose, identity, issue
from .project import setup


def due(s, lead, at):
    deadline = instant(s.data["starts_at"]) - timedelta(minutes=lead)
    seconds = (at - deadline).total_seconds()
    return -240 <= seconds <= (320 if lead == 15 else 0)


def measure(s, src, feed, w4, dest, at, fetch=depth.fetch):
    tip = instant(s.data["starts_at"])
    age = (at - tip).total_seconds() + 900
    delays = [t for t in depth.DELAYS if 0 <= age - t <= depth.WINDOW]
    if not delays:
        return None
    status, record = choose(src, feed, w4, dest, s, 15)
    if record:
        for t in delays:
            for spec in batches(s.event_id, record, 15, t):
                fetch(spec, FOLDER)
    return status


def cycle(db, engine, a, src, feeds, w4, dest, refresh):
    at = now()
    games, labels = facts(db.view(engine.scope), at)
    events = [
        s
        for s in games.values()
        if s.event_id.startswith("002") and slate(s) and s.data["status"] == "scheduled"
    ]
    status = dict(
        pid=os.getpid(),
        until=stamp(UNTIL),
        model=dest.trial,
        scheduled=len(events),
        errors=[],
        active=0,
        versions=a["versions"],
    )
    measuring = Counter()
    for s in events:
        if not due(s, 15, at):
            continue
        status["active"] += 1
        try:
            outcome = measure(s, src, feeds[15], w4, dest, now())
            if outcome:
                measuring[outcome] += 1
        except Exception as exc:
            status["errors"].append([s.event_id, "depth", str(exc)[:180]])
            traceback.print_exc()
    status["sampling"] = dict(measuring)
    for lead, feed in feeds.items():
        for s in events:
            if not due(s, lead, at):
                continue
            if lead == 30:
                status["active"] += 1
            deadline = instant(s.data["starts_at"]) - timedelta(minutes=lead)
            if not deadline - timedelta(seconds=180) <= at <= deadline:
                continue
            try:
                issue(db, engine, a, src, feed, dest, s, lead)
            except Exception as exc:
                status["errors"].append([s.event_id, lead, str(exc)[:180]])
                traceback.print_exc()
    status["issued"] = dest.db.execute(
        "SELECT count(*) FROM decisions WHERE trial=?", (dest.trial,)
    ).fetchone()[0]
    if not status["active"] and time.monotonic() >= refresh:
        for lead, feed in feeds.items():
            try:
                report = evaluate(games, labels, db, src, feed, w4, dest, lead, at)
                state(ROOT / f"grade{lead}.json", report)
                if report["errors"] or report["settlement_errors"]:
                    status["errors"].append(
                        [lead, "grading", report["errors"], report["settlement_errors"]]
                    )
            except Exception as exc:
                status["errors"].append([lead, "grading", str(exc)[:180]])
                traceback.print_exc()
        refresh = time.monotonic() + 300
    return status, refresh


def run(write):
    engine = Engine()
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = setup(db, engine)
        model = identity(a)
        versions = a["versions"]
        src = stack.enter_context(closing(Decisions(versions["source"])))
        w4 = stack.enter_context(closing(ReadOnly(CONTROL, versions["W4"])))
        feeds = {
            t: stack.enter_context(closing(ReadOnly(path, versions[k])))
            for t, path, k in ((30, EARLY, "W11"), (15, LATE, "W12"))
        }
        print(model, versions, flush=True)
        if not write:
            return
        require(now() < UNTIL, "trial ended")
        FOLDER.mkdir(exist_ok=True)
        lock = stack.enter_context((ROOT / "pilot.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dest = stack.enter_context(closing(Store(LEDGER, model)))
        require(
            not dest.db.execute(
                "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
            ).fetchone(),
            "trial drift",
        )
        refresh = 0
        while now() < UNTIL:
            try:
                status, refresh = cycle(db, engine, a, src, feeds, w4, dest, refresh)
            except Exception as exc:
                status = dict(
                    pid=os.getpid(), model=model, errors=[["cycle", str(exc)[:180]]], active=1
                )
                traceback.print_exc()
            state(ROOT / "status.json", dict(status, at=stamp(now())))
            time.sleep(max(0, min(1 if status["active"] else 45, (UNTIL - now()).total_seconds())))
        state(ROOT / "status.json", dict(status, at=stamp(now()), completed=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
