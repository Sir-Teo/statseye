"""Local W11 paper collector consuming verified E1 and W10 snapshot pairs."""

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
from research.receipt.grade import WINDOW, allowed, validate
from research.receipt.pilot import FILE as SOURCE_FILE
from research.receipt.pilot import identity
from research.rotation.pilot import END, slate, state
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import EXCHANGE
from statseye.prospective import now

from .export import FREEZE
from .features import HERE, ROOT
from .grade import LEAD, check, grade
from .live import project_game, setup

UNTIL = END + timedelta(hours=14)
LEDGER = ROOT / "dec14.sqlite"


class Receipt(Store):
    def __init__(self, model):
        self.trial = model
        self.db = read_db(SOURCE_FILE)


def models(engine, a):
    src, receipt = identity(engine)
    pin = json.loads((HERE / "check.json").read_text())
    require(
        src == pin["trial"] and receipt == pin["model"] and a["version"] == pin["W4"],
        "source drift",
    )
    files = {
        name: checksum(HERE / name)
        for name in (
            "check.json",
            "pilot.md",
            "pilot.py",
            "features.py",
            "grade.py",
            "live.py",
            "export.py",
            "export.json",
            "fit.py",
        )
    }
    return src, receipt, digest(canonical(files))


def offers(db, engine, row, at):
    view = db.view(engine.scope, watermark=row["watermark"])
    snap = view.snapshot(row["event"], instant(row["cutoff"]), inputs_only=True)
    books = {
        v.data["stat"]: v for v in snap.facts if v.source == EXCHANGE and v.kind == "player_book"
    }
    out = []
    for line in row["lines"]:
        if line["kind"] != "prop" or instant(line["expires"]) <= at:
            continue
        fact = books[line["stat"]]
        pid, strike, yes, no = fact.data["quotes"][line["key"]]
        require(
            fact.revision == line["revision"]
            and pid == line["player"]
            and strike == line["line"]
            and abs(line["mid"] - (yes + 1 - no) / 2) < 1e-9
            and abs(line["width"] - (yes + no - 1)) < 1e-9
            and fact.published_at <= fact.available_at <= snap.cutoff,
            "quote drift",
        )
        out.append(
            dict(
                key=line["key"],
                player=pid,
                stat=line["stat"],
                threshold=int(strike + 0.5),
                width=line["width"],
                mid=line["mid"],
                published=stamp(fact.published_at),
                expires=line["expires"],
            )
        )
    return out


def admissible(entry, s, at):
    if not entry or entry["lead"] != 30 or not slate(s) or s.data["status"] != "scheduled":
        return False
    tip = instant(s.data["starts_at"])
    return (
        entry["event"] == s.event_id
        and entry["teams"] == s.data["participants"]
        and instant(entry["starts"]) == tip
        and instant(entry["cutoff"]).timestamp() >= FREEZE
        and instant(entry["finished"]) <= at
        and allowed(instant(entry["cutoff"]), at, tip - LEAD)
    )


def issue(engine, a, db, src, feed, store, s, clock=now):
    entry = feed.latest(s.event_id)
    if not admissible(entry, s, clock()):
        return False
    validate(entry, feed.trial, 30)
    previous = store.latest(s.event_id)
    key = digest(canonical(entry))
    if previous and previous["receipt"] == key:
        return False
    row = next(src.rows("AND hash=?", (entry["source"],)), None)
    require(
        row and entry["source_trial"] == src.trial and row["finished"] == entry["source_finished"],
        "missing E1 record",
    )
    players = project_game(db, engine, a, row, entry)
    lines = offers(db, engine, row, clock())
    finished = clock()
    if not admissible(entry, s, finished):
        return False
    result = dict(
        event=s.event_id,
        model=store.trial,
        teams=row["teams"],
        starts=row["starts"],
        cutoff=row["cutoff"],
        finished=stamp(finished),
        source=entry["source"],
        receipt=key,
        receipt_finished=entry["finished"],
        watermark=row["watermark"],
        snapshot=row["snapshot"],
        players=players,
        lines=[r for r in lines if finished < instant(r["expires"])],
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
            receipt=feed.trial,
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
                if s.source == SOURCE and slate(s) and s.data["status"] == "scheduled"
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
    a = setup(engine)
    src, receipt, model = models(engine, a)
    if not write:
        print(canonical(dict(source=src, receipt=receipt, model=model)))
        return
    with (ROOT / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        with (
            Reader() as db,
            closing(Decisions(src)) as e1,
            closing(Receipt(receipt)) as feed,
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
