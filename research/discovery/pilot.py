"""W430. One local read-only subscription to issued forecasts. No network."""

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
from research.halftime import grade, persistence, pilot
from research.rotation.pilot import state
from statseye.core import canonical, digest
from statseye.journal import Journal

from . import forward
from .freeze import HERE, PLAN, ROOT

DIR = ROOT / "20261214"
DB = DIR / "discovery.sqlite"
STOP = int(datetime(2026, 12, 15, 5, 15, tzinfo=UTC).timestamp())


def identity(parent):
    frozen = json.loads((HERE / "freeze.json").read_text())
    require(
        frozen["source"] == checksum(HERE / "retained.json")
        and frozen["plan"] == PLAN == checksum(HERE / "forward.md")
        and frozen["check"]["tight_points"] == 5587,
        "unverified release",
    )
    files = [
        HERE / f
        for f in (
            "freeze.py",
            "freeze.json",
            "retained.py",
            "model.py",
            "forward.py",
            "pilot.py",
            "forward.md",
        )
    ]
    files.append(pilot.HERE / "persistence.py")
    return digest(
        canonical(dict(parent=parent, files={p.name: checksum(p) for p in files}))
    ), frozen["weights"]


class Listener:
    def __init__(self, stack, write):
        self.parent = pilot.Worker(stack, False)
        self.trial, self.weights = identity(self.parent.trial)
        self.sources = self.parent.sources
        self.db = self.parent.receipts
        self.watch = stack.enter_context(closing(read_db(pilot.DEST)))
        self.journal = stack.enter_context(Journal(DB, self.trial, read_only=not write))
        self.entries = {}
        self.rows = {}
        self.head = self.journal.initial
        self.refresh()
        for e in self.journal.replay():
            require(
                e.kind == "discovery" and e.key == e.payload["event"] and e.key not in self.rows,
                "invalid discovery record",
            )
            self.rows[e.key] = e.payload
            self.head = e.head
        self.verify()

    def refresh(self):
        count = self.watch.execute("SELECT count(*) FROM journal_entries").fetchone()[0]
        require(count >= len(self.entries), "parent truncated")
        if count == len(self.entries):
            return
        for entry in self.parent.journal.replay():
            k = entry.key
            require(
                entry.kind == "halftime"
                and k == entry.payload["event"]
                and (k not in self.entries or self.entries[k].head == entry.head),
                "parent changed",
            )
            self.entries[k] = entry

    def args(self, key):
        entry = self.entries[key]
        game = self.sources.rows[entry.payload["espn"]]
        return entry, self.db, game, self.sources.mapping, self.weights

    def verify(self):
        self.refresh()
        parents = grade.replay(
            [e.payload for e in self.entries.values()], self.sources, self.db, self.parent.models
        )
        for k, row in self.rows.items():
            forward.verify(row, *self.args(k))
        return dict(trial=self.trial, head=self.head, parents=parents, verified=len(self.rows))

    def cycle(self):
        self.refresh()
        errors = {}
        for key in self.entries:
            if key in self.rows:
                continue
            try:
                result = forward.record(*self.args(key))
                if result is not None:
                    self.head = self.journal.append("discovery", key, result, after=self.head)
                    self.rows[key] = result
            except Exception as exc:
                errors[key] = str(exc)[:140]
                traceback.print_exc()
        return dict(
            trial=self.trial,
            head=self.head,
            pid=os.getpid(),
            at=time.time(),
            stop=STOP,
            parents=len(self.entries),
            issued=len(self.rows),
            errors=errors,
            lines={k: len(v["lines"]) for k, v in self.rows.items()},
            missed=[
                k
                for k in self.entries
                if k not in self.rows and time.time() >= self.entries[k].payload["cut"] + 20
            ],
        )

    def report(self):
        now = time.time()

        def stream():
            for k, row in self.rows.items():
                entry, db, game, mapping, _ = self.args(k)
                yield row, entry.payload, game, mapping, *persistence.stream(db, game)

        return dict(trial=self.trial, head=self.head, **forward.grade(stream(), now))

    def run(self):
        games = self.sources.rows.values()
        opening = min(r["tip"] for r in games) + 2700
        closing_time = max(r["tip"] for r in games) + 6600
        verify_at = 0
        while True:
            now = time.time()
            try:
                status = self.cycle()
                if now >= closing_time and (now >= verify_at or now >= STOP):
                    state(DIR / "audit.json", self.verify())
                    state(DIR / "grade.json", self.report())
                    verify_at = now + 600
                state(DIR / "status.json", dict(status, completed=now >= STOP))
            except Exception as exc:
                traceback.print_exc()
                state(DIR / "status.json", dict(error=str(exc)[:160], at=now, pid=os.getpid()))
            if now >= STOP:
                return
            delay = 1 if opening <= now < closing_time else 90
            time.sleep(max(0.1, min(delay, opening - now if now < opening else STOP - now)))


def main(action):
    require(action in ("record", "audit", "grade"), "unknown action")
    with ExitStack() as stack:
        if action == "record":
            require(time.time() < STOP, "slate closed")
            DIR.mkdir(parents=True, exist_ok=True)
            lock = stack.enter_context((DIR / "lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker = Listener(stack, action == "record")
        if action == "record":
            worker.run()
        else:
            print(
                json.dumps(
                    worker.verify() if action == "audit" else worker.report(),
                    indent=2,
                    allow_nan=False,
                )
            )


if __name__ == "__main__":
    main(sys.argv[1])
