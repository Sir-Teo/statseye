"""W152. One bounded local observer. No network or order interface."""

import argparse
import fcntl
import json
import os
import time
import traceback
from pathlib import Path

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Reader
from research.receipt.grade import END, START, UNTIL
from statseye.core import canonical, digest, instant, stamp
from statseye.journal import Journal
from statseye.nba_feeds import SOURCE
from statseye.prospective import now

from .archive import records
from .books import HERE, LEADS, ROOT, SCOPE, SEC, observe, snapshot
from .model import aggregate, comparisons, grade, initialize, project

FILE = ROOT / "trial.sqlite"


def identity():
    files = [
        HERE / v
        for v in (
            "books.py",
            "pilot.py",
            "model.py",
            "pilot.md",
            "seed.json",
            "check.json",
            "local.json",
            "archive.py",
        )
    ]
    files.extend(HERE.parent / k for k in ("price_trial/project.py", "receipt/grade.py"))
    files.extend(
        Path("src/statseye") / k
        for k in (
            "backoff.py",
            "observation.py",
            "journal.py",
            "exchange.py",
            "core.py",
            "ledger.py",
        )
    )
    return digest(canonical([checksum(p) for p in files]))


def seed():
    model, stats, trace = initialize(records())
    ref = json.loads((HERE / "seed.json").read_text())
    require(
        ref["trace"] == trace
        and ref["summary"] == aggregate(stats)
        and ref["plan"] == checksum(HERE / "pilot.md")
        and ref["source"] == checksum(HERE / "local.json"),
        "W151 seed drift",
    )
    check = json.loads((HERE / "check.json").read_text())
    require(
        check["seed"] == checksum(HERE / "seed.json")
        and check["predictions"] == digest(canonical(trace))
        and check["grades"] == digest(canonical(stats))
        and check["resolved"] == check["issued"] == len(stats),
        "dry run mismatch",
    )
    return model


def schedule(db, at, watermark):
    return {
        v.event_id: v
        for v in db.view(SCOPE, watermark=watermark).at(at, kind="schedule")
        if v.source == SOURCE
        and v.event_id.startswith("002")
        and START <= instant(v.data["starts_at"]) < END
    }


def slot(event, tip, lead):
    return f"{event}/{stamp(tip)}/{lead}"


def decision(db, model, event, tip, lead, watermark):
    require(lead in LEADS, "wrong horizon")
    deadline = tip - lead * 60 * SEC
    cut = deadline - 15 * SEC
    s = schedule(db, cut, watermark).get(event)
    if not s or s.data["status"] != "scheduled" or instant(s.data["starts_at"]) != tip:
        return None
    source = snapshot(db, event, deadline, watermark)
    return dict(
        event=event,
        starts=stamp(tip),
        deadline=stamp(deadline),
        lead=lead,
        cutoff=stamp(cut),
        watermark=watermark,
        schedule=s.revision,
        teams=s.data["participants"],
        **source,
        predictions=project(model, source["lines"], lead, cut),
    )


def resolve(db, row, watermark):
    event = row["event"]
    t = instant(row["deadline"])
    release = t + 390 * SEC
    s = schedule(db, release, watermark).get(event)
    valid = (
        s
        and s.data["status"] == "scheduled"
        and s.data["participants"] == row["teams"]
        and instant(s.data["starts_at"]) == instant(row["starts"])
    )
    return dict(
        watermark=watermark,
        release=stamp(release),
        labels=observe(db, event, t, row["lines"], release, watermark) if valid else None,
    )


class Trial:
    def __init__(self, db, journal):
        self.db = db
        self.log = journal
        self.model = seed()
        self.issued = set()
        self.pending = {}
        self.grades = []
        self.void = []
        self.head = journal.initial
        self.last = START - 2 * 3600 * SEC
        for entry in journal.replay():
            k = entry.key
            r = entry.payload
            if entry.kind == "issue":
                tip = instant(r["starts"])
                require(
                    k == slot(r["event"], tip, r["lead"]) and k not in self.issued,
                    "duplicate deadline",
                )
                expected = decision(db, self.model, r["event"], tip, r["lead"], r["watermark"])
                require(
                    expected is not None
                    and canonical(r) == canonical(dict(expected, finished=r["finished"])),
                    "forecast replay mismatch",
                )
                self.accept(k, r)
            else:
                require(entry.kind == "grade" and k in self.pending, "grade without prediction")
                expected = resolve(db, self.pending[k], r["watermark"])
                require(
                    canonical(r) == canonical(dict(expected, finished=r["finished"])),
                    "target drift",
                )
                self.learn(k, r)
            self.head = entry.head

    def accept(self, k, row):
        cut, done = instant(row["cutoff"]), instant(row["finished"])
        require(
            cut <= done <= instant(row["deadline"]) and done >= self.last, "missed issue deadline"
        )
        self.last = done
        self.issued.add(k)
        self.pending[k] = row

    def learn(self, k, row):
        done = instant(row["finished"])
        require(done >= instant(row["release"]) and done >= self.last, "early grade")
        original = self.pending.pop(k)
        if row["labels"] is None:
            self.void.append(k)
        else:
            self.grades.append(grade(self.model, original, row["labels"]))
        self.last = done

    def feedback(self, clock):
        for k, v in sorted(self.pending.items(), key=lambda item: (item[1]["deadline"], item[0])):
            if clock() < instant(v["deadline"]) + 390 * SEC:
                break
            result = resolve(self.db, v, self.db.watermark)
            result["finished"] = stamp(clock())
            self.head = self.log.append("grade", k, result, after=self.head)
            self.learn(k, result)

    def issue(self, event, tip, lead, clock):
        key = slot(event, tip, lead)
        deadline = tip - lead * 60 * SEC
        if key in self.issued or not deadline - 15 * SEC <= clock() <= deadline:
            return False
        row = decision(self.db, self.model, event, tip, lead, self.db.watermark)
        if row is None:
            return False
        done = clock()
        if done > deadline - SEC or done < instant(row["cutoff"]):
            return False
        row["finished"] = stamp(done)
        require(done >= self.last, "clock regression")
        self.head = self.log.append("issue", key, row, after=self.head)
        self.accept(key, row)
        return True

    def cycle(self, clock=now):
        self.feedback(clock)
        at = clock()
        planned = set()
        missed = []
        wake = min(UNTIL, at + 45 * SEC)
        for event, s in sorted(schedule(self.db, at, self.db.watermark).items()):
            tip = instant(s.data["starts_at"])
            for lead in LEADS:
                key = slot(event, tip, lead)
                planned.add(key)
                deadline = tip - lead * 60 * SEC
                if key in self.issued:
                    continue
                if at > deadline:
                    missed.append(key)
                elif s.data["status"] == "scheduled":
                    if at >= deadline - 15 * SEC:
                        self.issue(event, tip, lead, clock)
                        wake = min(wake, at + SEC)
                    else:
                        wake = min(wake, deadline - 15 * SEC)
        for v in self.pending.values():
            wake = min(wake, instant(v["deadline"]) + 390 * SEC)
        return wake, planned, missed

    def report(self, at, planned, missed):
        summary = aggregate(self.grades)
        count = len(planned | self.issued)
        ready = (
            at >= UNTIL
            and not self.pending
            and count > 0
            and summary["days"] >= 20
            and summary["games"] >= 100
            and sum(r["quotes"] > 0 for r in self.grades) >= 0.9 * count
        )
        bounds = comparisons(self.grades) if ready else None
        return dict(
            at=stamp(at),
            head=self.head,
            summary=summary,
            thirty=aggregate([v for v in self.grades if v["lead"] == 30]),
            issued=len(self.issued),
            expected=count,
            missed=missed,
            pending=sorted(self.pending),
            void=self.void,
            empty=sum(r["quotes"] == 0 for r in self.grades),
            intervals=bounds,
            passed=bool(bounds and all(bounds[k][1] < 0 for k in ("direct", "pooled", "constant"))),
        )


def run(record):
    version = identity()
    print(version, flush=True)
    if not record:
        if FILE.exists():
            with Reader() as db, Journal(FILE, version, read_only=True) as journal:
                state = Trial(db, journal)
                print(state.head, len(state.issued), len(state.grades))
        else:
            seed()
        return
    require(now() < UNTIL, "closed pilot")
    with (ROOT / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with Reader() as db, Journal(FILE, version) as journal:
            trial = Trial(db, journal)
            while True:
                at = now()
                try:
                    wake, planned, missed = trial.cycle()
                    stats = trial.report(at, planned, missed)
                    write(ROOT / "grade.json", stats)
                    write(
                        ROOT / "status.json",
                        dict(
                            at=stamp(now()),
                            until=stamp(UNTIL),
                            pid=os.getpid(),
                            version=version,
                            complete=at >= UNTIL,
                            issued=len(trial.issued),
                            pending=len(trial.pending),
                            graded=len(trial.grades),
                            missed=len(missed),
                            planned=len(planned),
                            errors=[],
                        ),
                    )
                except Exception as exc:
                    traceback.print_exc()
                    write(
                        ROOT / "status.json",
                        dict(
                            at=stamp(now()),
                            version=version,
                            complete=False,
                            errors=[str(exc)[:200]],
                        ),
                    )
                    if at >= UNTIL:
                        raise
                    time.sleep(3)
                    trial = Trial(db, journal)
                    continue
                if at >= UNTIL:
                    return
                time.sleep(max(0.1, (wake - now()).total_seconds()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--record", action="store_true")
    run(p.parse_args().record)
