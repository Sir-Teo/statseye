"""Run, audit and inspect E1 without modifying the collector or its forecasts."""

import argparse
import fcntl
import json
import shutil
import time
import traceback
from contextlib import closing
from datetime import UTC, datetime, timedelta

from research.arena.data import checksum, require
from statseye import Ledger
from statseye.core import canonical, digest, instant, stamp
from statseye.nba_feeds import SOURCE
from statseye.prospective import now

from .evaluate import monday, report, weekly
from .models import HERE, LIVE, ROOT, verify_bundle
from .project import Engine, finalize
from .store import Store


def publish(name, data):
    path = ROOT / (name + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(canonical(data) + "\n")
    tmp.replace(path)


def identity(model):
    code = {
        name: checksum(HERE / (name + ".py"))
        for name in ("service", "evaluate", "project", "models", "store", "width")
    }
    for name in (
        "frontier/counts",
        "frontier/robustness",
        "arena/rotation",
        "arena/games",
        "../src/statseye/nba_features",
        "../src/statseye/live_nba",
        "../src/statseye/exchange",
    ):
        code[name] = checksum(HERE.parent / (name + ".py"))
    for name in ("width.json", "width-plan.md"):
        code[name] = checksum(HERE / name)
    return digest(canonical([model, code]))


def issue(engine, view, store, heartbeat, adaptive, clock=now):
    at = clock()
    engine.prepare(view, at)
    emitted = []
    errors = []
    for s in view.at(at, kind="schedule"):
        if (
            s.source != SOURCE
            or s.data["status"] != "scheduled"
            or instant(s.data["starts_at"]) <= at
        ):
            continue
        event = s.event_id
        try:
            snap = view.snapshot(event, at, inputs_only=True)
            row = engine.project(snap, heartbeat, adaptive)
            if row is None:
                continue
            row = finalize(row, clock())
            if row is None:
                continue
            if view.ledger.watermark != view.watermark:
                raise RuntimeError("feed changed during inference")
            store.append(row)
            emitted.append(row)
        except Exception as exc:
            errors.append(dict(event=event, error=str(exc)))
    return emitted, errors


def compact(row):
    lines = row["lines"]
    estimates = row["estimates"]
    markets = {}
    for r in lines:
        if r["kind"] != "prop":
            markets[r["kind"]] = {
                k: r[k]
                for k in (
                    "line",
                    "price",
                    "informed",
                    "independent",
                    "fallback",
                    "routed",
                    "expires",
                )
            }
    return dict(
        event=row["event"],
        starts=row["starts"],
        finished=row["finished"],
        teams=row["teams"],
        health=row["health"],
        players=len(row["players"]),
        props=sum(r["kind"] == "prop" for r in lines),
        estimates=estimates,
        markets=markets,
        without_quote="independent"
        if all(v == "healthy" for v in row["health"].values())
        else "fallback",
    )


def audit(engine, db, store):
    count = 0
    cache = {}
    for row in store.rows("ORDER BY id"):
        view = db.view(engine.scope, watermark=row["watermark"])
        at = instant(row["cutoff"])
        engine.prepare(view, at)
        week = monday(at)
        if week not in cache:
            cache[week] = weekly(store, view, at, engine.spec["market"])
        snap = view.snapshot(row["event"], at, inputs_only=True)
        expected = engine.project(snap, instant(row["heartbeat"]), cache[week])
        require(expected is not None, "ineligible prediction")
        require(
            canonical(finalize(expected, instant(row["finished"]))) == canonical(row),
            "replay mismatch",
        )
        count += 1
    require(count, "no predictions in this trial")
    return dict(trial=store.trial, verified=count)


def loop(engine, db, store, once):
    last = None
    adaptive = None
    graded = None
    last_success = None
    start = now()
    while now() < datetime(2027, 7, 1, tzinfo=UTC):
        try:
            status = json.loads((LIVE.parent / "status.json").read_text())
            heartbeat = instant(status["finished"])
            at = now()
            require(
                heartbeat <= at and status["model"] == engine.base.model,
                "source model or clock mismatch",
            )
            stale = at - heartbeat > timedelta(seconds=150)
            # Wait for the collector's complete batch, never use a partially processed cycle.
            if (
                last != heartbeat
                or stale
                and (last_success is None or (at - last_success).total_seconds() >= 55)
            ):
                free = shutil.disk_usage(ROOT).free
                require(free > 2 * (1 << 30), "less than 2 GiB free, pausing the trial writer")
                view = db.view(engine.scope, watermark=None if stale else status["watermark"])
                if view.watermark != db.watermark:
                    if once:
                        raise RuntimeError("collector is writing")
                    time.sleep(2)
                    continue
                if not adaptive or adaptive["week"] != stamp(monday(at)):
                    adaptive = weekly(store, view, at, engine.spec["market"])
                emitted, errors = issue(engine, view, store, heartbeat, adaptive)
                last_success = now()
                state = dict(
                    trial=store.trial,
                    model=engine.model,
                    started=stamp(start),
                    finished=stamp(last_success),
                    source=stamp(heartbeat),
                    collector_stale=stale,
                    free_gib=round(free / (1 << 30), 2),
                    source_errors=status["errors"],
                    errors=errors,
                    watermark=view.watermark,
                    adaptive=adaptive,
                    games=[compact(r) for r in emitted],
                )
                publish("status", state)
                if not graded or (last_success - graded).total_seconds() >= 300 or once:
                    publish("scores", report(store, view, last_success))
                    graded = last_success
                last = heartbeat
                if once:
                    print(canonical(state))
                    return int(bool(errors))
        except Exception as error:
            if once:
                raise
            traceback.print_exc()
            publish(
                "status",
                dict(trial=store.trial, finished=stamp(now()), errors=[str(error)], games=[]),
            )
            time.sleep(10)
        time.sleep(4)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "once", "audit", "status", "latest", "grade"))
    parser.add_argument("--event")
    args = parser.parse_args()
    if args.action == "status":
        state = json.loads((ROOT / "status.json").read_text())
        state["age_seconds"] = (now() - instant(state["finished"])).total_seconds()
        print(canonical(state))
        return int(
            state["age_seconds"] > 150
            or bool(state["errors"])
            or state.get("collector_stale", True)
        )
    require(LIVE.is_file(), "collector ledger missing")
    model = verify_bundle()
    trial = identity(model)
    with (ROOT / "worker.lock").open("a") as lock:
        if args.action in ("run", "once"):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with Ledger(LIVE) as db, closing(Store(ROOT / "decisions.sqlite", trial)) as store:
            db._db.execute("PRAGMA query_only=ON")
            if args.action == "latest":
                if not args.event:
                    parser.error("latest requires --event")
                row = store.latest(args.event)
                require(row is not None, "unknown event")
                print(canonical(row))
            elif args.action == "grade":
                from statseye.nba import scope

                print(canonical(report(store, db.view(scope(2027)), now())))
            else:
                engine = Engine()
                if args.action == "audit":
                    print(canonical(audit(engine, db, store)))
                else:
                    return loop(engine, db, store, args.action == "once")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
