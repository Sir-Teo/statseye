"""Bounded local worker. Read-only public data, append-only paper predictions."""

import argparse
import fcntl
import json
import os
import time
from datetime import timedelta

from statseye import Ledger
from statseye.core import canonical, instant, stamp
from statseye.prospective import capture, now

from .feed import END, FIXTURES, RESULTS, SCOPE, SOURCE, STOP, download, updates
from .trial import ROOT, grade, issue, results, state

FOLDER = ROOT / "paper"
DB = FOLDER / "trial.sqlite"


def publish(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False, sort_keys=True, indent=2) + "\n")
    temp.replace(path)


def ingest(db, batch, clock=now):
    rows, count = updates(batch)
    res = capture(
        db, SCOPE, SOURCE, rows, received=batch.received, clock=clock, provenance=batch.metadata()
    )
    return dict(**batch.metadata(), counts=count, inserted=res.inserted, watermark=res.watermark)


def pending(db, t):
    view = db.view(SCOPE)
    resolved = results(view, t)
    leagues = set()
    for f in view.at(t, kind="schedule"):
        tip = instant(f.data["starts_at"])
        label = resolved.get(f.event_id)
        if tip + timedelta(days=1) <= t and (not label or label.data["close"] is None):
            leagues.add(f.data["league"])
    return sorted(leagues)


def poll(db, model, last):
    start = now()
    report = dict(
        at=stamp(start),
        pid=os.getpid(),
        model=model.id,
        errors=[],
        fetches=[],
        issued=0,
        until=stamp(STOP),
    )

    def read(file):
        try:
            batch = download(file, FOLDER / "raw")
            receipt = ingest(db, batch)
            report["fetches"].append(receipt)
            last[file] = batch.received
            return True
        except Exception as e:
            report["errors"].append(dict(file=file, error=f"{type(e).__name__}: {e}"))
            return False

    read(RESULTS)
    for k in pending(db, start):
        file = f"mmz4281/2627/{k}.csv"
        if file not in last or start - last[file] >= timedelta(hours=22):
            read(file)
    if now() < END and read(FIXTURES):
        report["issued"] = issue(db, model)
    result = grade(db, model, now())
    publish(FOLDER / "grade.json", result)
    report.update(verified=result["verified"], finished=stamp(now()))
    return report


def run(watch):
    FOLDER.mkdir(parents=True, exist_ok=True)
    with (FOLDER / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        model = state()
        pin = FOLDER / "frozen.txt"
        if not pin.exists():
            with pin.open("x") as f:
                f.write(model.id + "\n")
        if pin.read_text().strip() != model.id:
            raise ValueError("frozen trial changed")
        last = {}
        with Ledger(DB) as db:
            db.verify()
            # Fail before any new writes if prior forecasts no longer reproduce.
            grade(db, model, now())
            while now() < STOP:
                report = poll(db, model, last)
                publish(FOLDER / "status.json", report)
                with (FOLDER / "polls.jsonl").open("a") as f:
                    f.write(canonical(report) + "\n")
                print(canonical(report), flush=True)
                if not watch:
                    return
                time.sleep(max(0, min(10800, (STOP - now()).total_seconds())))
            publish(FOLDER / "status.json", dict(at=stamp(now()), completed=True, model=model.id))


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--once", action="store_true")
    group.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    if args.watch or args.once:
        run(args.watch)
        return
    if not DB.is_file():
        raise ValueError("no recorded trial")
    with Ledger(DB) as db:
        db.verify()
        print(json.dumps(grade(db, state(), now()), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
