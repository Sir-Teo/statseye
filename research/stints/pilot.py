"""One-slate paper trial using read-only W11 and E1 decisions."""

import argparse
import fcntl
import json
import os
import time
import traceback
from contextlib import closing
from datetime import timedelta

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.edge.live import Decisions, Reader
from research.race.project import SOURCE, Engine
from research.race.store import Store
from research.receipt.grade import WINDOW, allowed
from research.redistribution import pilot as previous
from research.redistribution.grade import check as check_anchor
from research.redistribution.pilot import UNTIL, offers
from research.rotation.pilot import slate, state
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .grade import LEAD, check, grade
from .live import project_game, setup
from .source import HERE, ROOT

LEDGER = ROOT / "dec14.sqlite"


class Anchor(Store):
    def __init__(self, trial):
        self.db = read_db(previous.LEDGER)
        self.trial = trial


def models(engine, a):
    prev = json.loads((previous.HERE / "check.json").read_text())
    trial, _, anchor = previous.models(engine, dict(version=prev["W4"]))
    pin = json.loads((HERE / "check.json").read_text())
    require(
        trial == pin["trial"]
        and anchor == pin["anchor"]
        and digest(canonical({e: stamp(t) for e, t in a["ready"].items()})) == pin["history"],
        "upstream or clock drift",
    )
    files = {
        name: checksum(HERE / name)
        for name in (
            "check.json",
            "pilot.md",
            "pilot.py",
            "history.py",
            "history.json",
            "grade.py",
            "live.py",
            "export.py",
            "export.json",
            "fit.py",
            "source.py",
        )
    }
    return trial, anchor, digest(canonical(files))


def admissible(row, s, at):
    if (
        not row
        or not s.event_id.startswith("002")
        or not slate(s)
        or s.data["status"] != "scheduled"
    ):
        return False
    tip = instant(s.data["starts_at"])
    return (
        row["event"] == s.event_id
        and row["teams"] == s.data["participants"]
        and instant(row["starts"]) == tip
        and allowed(instant(row["cutoff"]), instant(row["finished"]), tip - LEAD)
        and instant(row["finished"]) <= at <= tip - LEAD
    )


def issue(engine, a, db, src, feed, store, s, clock=now):
    tip = instant(s.data["starts_at"])
    row = src.latest(s.event_id)
    if not admissible(row, s, clock()):
        return False
    key = digest(canonical(row))
    last = store.latest(s.event_id)
    if last and last["source"] == key:
        return False
    old = feed.select(s.event_id, tip, tip - 2 * LEAD)
    if not old:
        return False
    check_anchor(old, s, feed.trial)
    players, lineups = project_game(db, engine, a, old, row)
    lines = offers(db, engine, row, clock())
    finished = clock()
    if not admissible(row, s, finished):
        return False
    result = dict(
        event=s.event_id,
        model=store.trial,
        teams=row["teams"],
        starts=row["starts"],
        cutoff=row["cutoff"],
        finished=stamp(finished),
        source=key,
        source_finished=row["finished"],
        source_trial=src.trial,
        heartbeat=row["heartbeat"],
        watermark=row["watermark"],
        snapshot=row["snapshot"],
        anchor=digest(canonical(old)),
        anchor_cutoff=old["cutoff"],
        anchor_finished=old["finished"],
        anchor_model=feed.trial,
        players=players,
        lineups=lineups,
        lines=[v for v in lines if v["player"] in players and instant(v["expires"]) > finished],
        missing_players=sum(v["player"] not in players for v in lines),
    )
    check(result, s, store.trial)
    store.append(result)
    return True


def record(engine, a, db, src, feed, store):
    refresh = 0
    while now() < UNTIL:
        status = dict(
            pid=os.getpid(),
            until=stamp(UNTIL),
            model=store.trial,
            anchor=feed.trial,
            source=src.trial,
            errors=[],
            active=0,
        )
        pause = 45
        try:
            at = now()
            view = db.view(engine.scope)
            games = [
                s
                for s in view.at(at, kind="schedule")
                if s.source == SOURCE
                and s.event_id.startswith("002")
                and slate(s)
                and s.data["status"] == "scheduled"
            ]
            status["scheduled"] = len(games)
            for s in games:
                deadline = instant(s.data["starts_at"]) - LEAD
                if deadline - WINDOW - timedelta(seconds=60) <= at <= deadline:
                    pause = 3
                    status["active"] += 1
                    try:
                        issue(engine, a, db, src, feed, store, s)
                    except Exception as exc:
                        status["errors"].append([s.event_id, str(exc)[:220]])
                        traceback.print_exc()
            status["issued"] = store.db.execute(
                "SELECT count(*) FROM decisions WHERE trial=?", (store.trial,)
            ).fetchone()[0]
            if pause > 3 and time.monotonic() >= refresh:
                state(ROOT / "grade.json", grade(view, store, at))
                refresh = time.monotonic() + 300
        except Exception as exc:
            traceback.print_exc()
            status["errors"].append(["cycle", str(exc)[:220]])
        state(ROOT / "status.json", dict(status, at=stamp(now())))
        time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))
    state(ROOT / "grade.json", grade(db.view(engine.scope), store, now()))
    state(ROOT / "status.json", dict(model=store.trial, completed=True, at=stamp(now())))


def run(write):
    engine = Engine()
    with Reader() as db:
        a = setup(engine, db)
        src, anchor, model = models(engine, a)
        if not write:
            print(canonical(dict(source=src, anchor=anchor, model=model)))
            return
        with (ROOT / "pilot.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
            with (
                closing(Decisions(src)) as e1,
                closing(Anchor(anchor)) as feed,
                closing(Store(LEDGER, model)) as store,
            ):
                require(
                    not store.db.execute(
                        "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
                    ).fetchone(),
                    "trial drift",
                )
                record(engine, a, db, e1, feed, store)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
