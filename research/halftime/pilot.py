"""W361–363. One-slate local paper forecasts from receipts already on this machine."""

import fcntl
import json
import os
import sys
import time
import traceback
from contextlib import ExitStack, closing
from datetime import UTC, datetime

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.intermission import receipts
from research.rotation.pilot import state
from statseye.core import canonical, digest
from statseye.journal import Journal

from .export import HERE, ROOT, restore
from .forecast import forecast
from .grade import grade, replay
from .inputs import Sources, Stream

STOP = datetime(2026, 12, 15, 19, tzinfo=UTC).timestamp()
DEST = ROOT / "dec14.sqlite"


def identity(src):
    pin = json.loads((HERE / "check.json").read_text())
    require(
        pin["export"] == checksum(HERE / "export.json") and pin["coverage"]["handoffs"] == 338,
        "handoff changed",
    )
    files = [
        HERE / v
        for v in (
            "plan.md",
            "export.py",
            "export.json",
            "inputs.py",
            "forecast.py",
            "grade.py",
            "pilot.py",
            "check.py",
            "check.json",
        )
    ]
    files.extend(
        HERE.parent / "intermission" / v
        for v in ("model.py", "plays.py", "receipts.py", "receipts.md")
    )
    files.extend(
        (
            receipts.source.TRIAL,
            HERE.parent / "universal" / "tails.py",
            HERE.parent / "prior" / "select.py",
        )
    )
    files.extend(
        HERE.parents[1] / "src" / "statseye" / v for v in ("remainder.py", "count_forest.py")
    )
    return digest(
        canonical(
            dict(
                sources={v.parent.name + "/" + v.name: checksum(v) for v in files},
                parent=src.trial,
                games=src.rows,
            )
        )
    )


def issue(tracker, sources, models, through, clock=time.time):
    initial = clock()
    if tracker.state(initial) != "ready":
        return None
    parent = sources.parent(tracker.game)
    if parent is None:
        return None
    payload = forecast(tracker, parent, sources.mapping, models)
    finished = clock()
    if finished < initial or tracker.state(finished) != "ready":
        return None
    return dict(payload, through=through, finished=finished)


class Worker:
    def __init__(self, stack, write):
        self.sources = Sources(stack)
        self.trial = identity(self.sources)
        self.models = restore()
        self.receipts = stack.enter_context(closing(read_db(receipts.DB)))
        self.journal = stack.enter_context(Journal(DEST, self.trial, read_only=not write))
        self.stream = Stream(self.sources.rows)
        self.rows = {}
        self.head = self.journal.initial
        for e in self.journal.replay():
            require(
                e.kind == "halftime" and e.key == e.payload["event"] and e.key not in self.rows,
                "changed journal",
            )
            self.rows[e.key] = e.payload
            self.head = e.head
        self.audit()

    def audit(self):
        return replay(list(self.rows.values()), self.sources, self.receipts, self.models)

    def grade(self):
        return grade(list(self.rows.values()), self.sources, time.time())

    def cycle(self):
        self.stream.read(self.receipts)
        at = time.time()
        require(self.stream.last <= at, "future receipt")
        statuses = {}
        errors = {}
        for tracker in self.stream.games.values():
            game = tracker.game
            event = game["event"]
            try:
                if event not in self.rows:
                    # Warm pregame reconstruction before a typical halftime.
                    if (
                        game["tip"] + 2400 <= at < game["tip"] + 6000
                        and event not in self.sources.parents
                        and event not in self.checked
                    ):
                        self.sources.parent(game)
                        self.checked.add(event)
                    row = issue(tracker, self.sources, self.models, self.stream.seq)
                    if row is not None:
                        self.head = self.journal.append("halftime", event, row, after=self.head)
                        self.rows[event] = row
                if event in self.rows:
                    row = self.rows[event]
                    statuses[event] = dict(
                        state="issued",
                        cut=row["cut"],
                        delay=row["finished"] - row["cut"],
                        players=len(row["people"]),
                        lines=len(row["lines"]),
                        skipped=row["skipped"],
                    )
                else:
                    status = tracker.state(at)
                    if status == "ready":
                        status = "missing pregame"
                    statuses[event] = dict(state=status, cut=tracker.cut)
            except Exception as exc:
                traceback.print_exc()
                errors[event] = str(exc)[:160]
        return dict(
            pid=os.getpid(),
            at=at,
            trial=self.trial,
            until=STOP,
            games=statuses,
            errors=errors,
            issued=len(self.rows),
            head=self.head,
            receipts=self.stream.seq,
        )

    def run(self):
        self.checked = set()
        start = min(r["tip"] for r in self.sources.rows.values()) + 2400
        end = max(r["tip"] for r in self.sources.rows.values()) + 6210
        next_grade = 0
        while True:
            at = time.time()
            try:
                status = self.cycle()
                status["completed"] = at >= STOP
                fast = start <= at <= end
                if not fast and (at >= next_grade or at >= STOP):
                    state(ROOT / "grade.json", self.grade())
                    state(ROOT / "audit.json", self.audit())
                    next_grade = at + 300
                state(ROOT / "status.json", status)
            except Exception as exc:
                traceback.print_exc()
                state(ROOT / "status.json", dict(error=str(exc)[:160], at=at, pid=os.getpid()))
                fast = False
            if at >= STOP:
                break
            time.sleep(1 if fast else max(1, min(90, start - at if at < start else 90, STOP - at)))


def main(action):
    require(action in ("record", "audit", "grade", "check"), "unknown action")
    with ExitStack() as stack:
        if action == "check":
            src = Sources(stack)
            print(identity(src), len(src.rows))
            return
        if action == "record":
            require(time.time() < STOP, "trial closed")
            lock = stack.enter_context((ROOT / "lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker = Worker(stack, action == "record")
        if action == "record":
            worker.run()
        else:
            print(json.dumps(getattr(worker, action)(), indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
