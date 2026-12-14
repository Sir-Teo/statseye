"""W195. Bounded local forward measurement. Read-only sources, one dedicated journal."""

import argparse
import fcntl
import json
import os
import time
import traceback
from contextlib import ExitStack, closing
from datetime import timedelta
from pathlib import Path

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.matchups import pilot as w19
from research.price_trial.pilot import chain
from research.race.evaluate import facts
from research.race.project import Engine
from research.retention.books import SCOPE, SEC
from research.rotation.pilot import END, START, state
from research.visibility.ledger import ReadOnly
from statseye.core import canonical, digest, instant, stamp
from statseye.journal import Journal
from statseye.prospective import now

from .project import offers, parameters, project, score, summarize
from .replay import HERE, ROOT

LEAD = timedelta(minutes=14)
WINDOW = 15 * SEC
UNTIL = END + timedelta(hours=14)
FILE = ROOT / "dec14.sqlite"


def identity(parent):
    ref = json.loads((HERE / "check.json").read_text())
    require(
        ref["parent"] == parent
        and ref["plan"] == checksum(HERE / "pilot.md")
        and ref["export"] == checksum(HERE.parent / "price_trial/export.json"),
        "upstream drift",
    )
    paths = [
        HERE / k
        for k in (
            "pilot.md",
            "pilot.py",
            "project.py",
            "replay.py",
            "plan.md",
            "check.py",
            "check.json",
            "balance.md",
        )
    ]
    paths.extend(
        HERE.parent / k
        for k in (
            "price_trial/project.py",
            "price_trial/export.py",
            "price_trial/pilot.py",
            "price_trial/export.json",
            "universal/tails.py",
            "joint/pilot.py",
            "joint/export.json",
            "joint/export.py",
            "conditional/aggregate.py",
            "retention/books.py",
            "race/evaluate.py",
            "race/store.py",
            "rotation/pilot.py",
            "matchups/pilot.py",
            "visibility/ledger.py",
            "edge/live.py",
        )
    )
    paths.extend(
        Path("src/statseye") / k
        for k in (
            "copula.py",
            "counts.py",
            "conditioning.py",
            "core.py",
            "ledger.py",
            "journal.py",
            "exchange.py",
        )
    )
    return digest(canonical([parent, *[checksum(path) for path in paths]]))


def eligible(s, tip):
    return bool(
        s
        and s.event_id.startswith("002")
        and START <= tip < END
        and instant(s.data["starts_at"]) == tip
        and s.data["status"] == "scheduled"
    )


def construct(db, stores, model, params, event, tip, watermark):
    deadline = tip - LEAD
    cut = deadline - WINDOW
    schedules, results = facts(db.view(SCOPE, watermark=watermark), cut)
    s = schedules.get(event)
    if not eligible(s, tip) or event in results:
        return None
    pair = chain(stores, s, model, tip - w19.LEAD)
    if not pair:
        return None
    _, parent = pair
    require(
        instant(parent["finished"]) <= cut and parent["watermark"] <= watermark, "future parent"
    )
    books, lines = offers(db, event, deadline, watermark)
    players = project(params, parent["players"], lines)
    return dict(
        event=event,
        teams=s.data["participants"],
        starts=stamp(tip),
        cutoff=stamp(cut),
        deadline=stamp(deadline),
        parent=digest(canonical(parent)),
        schedule=s.revision,
        watermark=watermark,
        books=books,
        lines=lines,
        players=players,
    )


def still_open(db, row, at, watermark):
    schedules, results = facts(db.view(SCOPE, watermark=watermark), at)
    event = row["event"]
    s = schedules.get(event)
    return bool(
        eligible(s, instant(row["starts"]))
        and s.data["participants"] == row["teams"]
        and event not in results
    )


def resolve(db, params, row, at, watermark):
    event = row["event"]
    tip = instant(row["starts"])
    if at < tip + timedelta(hours=12):
        return None
    schedules, results = facts(db.view(SCOPE, watermark=watermark), at)
    s = schedules.get(event)
    label = results.get(event)
    base = dict(at=stamp(at), watermark=watermark, source=digest(canonical(row)))
    if (
        not s
        or s.data["status"] in ("postponed", "cancelled")
        or instant(s.data["starts_at"]) != tip
        or s.data["participants"] != row["teams"]
    ):
        return dict(base, void=True)
    if not label:
        return None
    require(
        label.effective_at == tip and tip < label.available_at <= at and label.event_id == event,
        "invalid result clock",
    )
    return dict(
        base,
        void=False,
        label=label.revision,
        available=stamp(label.available_at),
        result=score(row, params, label.data["players"]),
    )


class Trial:
    def __init__(self, db, stores, model, params, journal):
        self.db = db
        self.stores = stores
        self.model = model
        self.params = params
        self.log = journal
        self.head = journal.initial
        self.rows = {}
        self.grades = {}
        for entry in journal.replay():
            k, r = entry.key, entry.payload
            if entry.kind == "forecast":
                require(k not in self.rows and k == r["event"], "duplicate forecast")
                tip = instant(r["starts"])
                expected = construct(db, stores, model, params, k, tip, r["watermark"])
                done = instant(r["finished"])
                require(
                    expected
                    and tip - LEAD - WINDOW <= done <= tip - LEAD - SEC
                    and r["check"] >= r["watermark"]
                    and still_open(db, r, done, r["check"])
                    and canonical(r)
                    == canonical(dict(expected, finished=r["finished"], check=r["check"])),
                    "forecast integrity failure",
                )
                self.rows[k] = r
            else:
                require(
                    entry.kind == "grade" and k in self.rows and k not in self.grades,
                    "orphan grade",
                )
                expected = resolve(db, params, self.rows[k], instant(r["at"]), r["watermark"])
                require(
                    expected
                    and r["watermark"] >= self.rows[k]["check"]
                    and canonical(r) == canonical(expected),
                    "grade integrity failure",
                )
                self.grades[k] = r
            self.head = entry.head

    def issue(self, event, tip, clock):
        deadline = tip - LEAD
        if event in self.rows or not deadline - WINDOW <= clock() <= deadline - SEC:
            return False
        row = construct(
            self.db, self.stores, self.model, self.params, event, tip, self.db.watermark
        )
        if row is None:
            return False
        watermark = self.db.watermark
        at = clock()
        if not still_open(self.db, row, at, watermark):
            return False
        done = clock()
        if not deadline - WINDOW <= at <= done <= deadline - SEC:
            return False
        row.update(check=watermark, finished=stamp(done))
        self.head = self.log.append("forecast", event, row, after=self.head)
        self.rows[event] = row
        return True

    def cycle(self, clock=now):
        at = clock()
        schedules, _ = facts(self.db.view(SCOPE), at)
        selected = {
            k: instant(s.data["starts_at"])
            for k, s in schedules.items()
            if k.startswith("002") and START <= instant(s.data["starts_at"]) < END
        }
        errors = {}
        active = 0
        missed = []
        for event, tip in sorted(selected.items()):
            if event in self.rows:
                continue
            left = (tip - LEAD - at).total_seconds()
            if left < 0:
                missed.append(event)
            elif left <= 90 and eligible(schedules[event], tip):
                active += 1
                try:
                    self.issue(event, tip, clock)
                except Exception as exc:
                    traceback.print_exc()
                    errors[event] = str(exc)[:200]
        if not active or at >= UNTIL:
            for event, row in self.rows.items():
                if event in self.grades:
                    continue
                try:
                    result = resolve(self.db, self.params, row, at, self.db.watermark)
                    if result:
                        self.head = self.log.append("grade", event, result, after=self.head)
                        self.grades[event] = result
                except Exception as exc:
                    traceback.print_exc()
                    errors[event] = str(exc)[:200]
        scored = [v["result"] for v in self.grades.values() if not v["void"]]
        return dict(
            scheduled=len(selected),
            active=active,
            issued=len(self.rows),
            missed=missed,
            pending=sorted(set(self.rows) - set(self.grades)),
            graded=len(scored),
            void=sorted(k for k, v in self.grades.items() if v["void"]),
            errors=errors,
            head=self.head,
            summary=None if errors else summarize(scored),
        )


def run(record):
    engine = Engine()
    params = parameters()
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = w19.setup(db, engine)
        parent = w19.identity(a)
        model = identity(parent)
        stores = [stack.enter_context(closing(Decisions(a["versions"]["source"])))]
        for file, trial in (
            (w19.previous.PARENT, a["versions"]["W11"]),
            (w19.previous.LEDGER, a["parent"]),
            (w19.LEDGER, parent),
        ):
            stores.append(stack.enter_context(closing(ReadOnly(file, trial))))
        if record:
            require(now() < UNTIL, "trial closed")
            pin = json.loads((HERE / "pilot.json").read_text())
            require(pin == dict(parent=parent, model=model), "unregistered version")
            lock = stack.enter_context((ROOT / "pilot.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif not FILE.exists():
            print(json.dumps(dict(parent=parent, model=model), sort_keys=True))
            return
        journal = stack.enter_context(Journal(FILE, model, read_only=not record))
        trial = Trial(db, stores, engine.model, params, journal)
        if not record:
            print(
                json.dumps(
                    dict(
                        parent=parent,
                        model=model,
                        issued=len(trial.rows),
                        resolved=len(trial.grades),
                        head=trial.head,
                    )
                )
            )
            return
        while True:
            done = now() >= UNTIL
            try:
                status = trial.cycle()
            except Exception as exc:
                traceback.print_exc()
                status = dict(errors={"cycle": str(exc)[:200]}, active=1)
            state(
                ROOT / "status.json",
                dict(
                    status,
                    completed=done,
                    at=stamp(now()),
                    model=model,
                    pid=os.getpid(),
                    until=stamp(UNTIL),
                ),
            )
            if done:
                return
            time.sleep(max(0, min(1 if status["active"] else 40, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
