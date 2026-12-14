"""W97. Freeze available component books locally before observing any transaction."""

import argparse
import fcntl
import json
import os
import time
from bisect import bisect_right
from contextlib import closing
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.joint.export import ARTIFACT, PIN
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import EXCHANGE, SERIES
from statseye.nba_feeds import Catalog

from .later import question, sample
from .receipt import assess, describe, epoch, item, ledger
from .source import HERE, ROOT, Cache, definitions, write

DEST = ROOT / "pilot"
END = instant("2026-12-15T18:00:00Z").timestamp()


def setup():
    slate = ROOT.parent / "bridge/slate.json"
    ref = HERE.parent / "bridge/pilot.json"
    require(checksum(slate) == json.loads(ref.read_text())["slate"], "unexpected slate")
    games = {
        v["tag"]: dict(tip=v["tip"], event=k, date=v["date"])
        for k, v in json.loads(slate.read_text())["games"].items()
    }
    times = sorted({g["tip"] - lead * 60 for g in games.values() for lead in range(10, 91, 10)})
    pin = json.loads(PIN.read_text())
    require(
        len(games) == 11
        and len(times) == 27
        and pin["latest"] < times[0]
        and checksum(ARTIFACT) == pin["artifact"],
        "calendar or model drift",
    )
    files = [slate, PIN, ARTIFACT, HERE / "pilot.md", *sorted(HERE.glob("*.py"))]
    files.extend(
        HERE.parent / n
        for n in (
            "linked/space.py",
            "linked/data.py",
            "edge/capture.py",
            "flow/features.py",
            "../src/statseye/dependence.py",
            "../src/statseye/events.py",
            "../src/statseye/copula.py",
            "../src/statseye/nba_feeds.py",
            "../src/statseye/exchange.py",
            "../src/statseye/core.py",
        )
    )
    files.extend(
        ROOT.parent / "nba" / f"{k}-2027.parquet"
        for k in ("team_seasons", "player_seasons", "schedule")
    )
    identity = digest(canonical([checksum(k) for k in files]))
    return games, times, dict(model=identity, times=times, grade_at=END)


def recent(t):
    lo, hi = [stamp(datetime.fromtimestamp(s, UTC)) for s in (t - 120, t - 15)]
    records = {}
    with closing(read_db()) as db:
        for event, subject, at, h, body in db.execute(
            "SELECT event,subject,available,hash,body FROM facts WHERE source=? AND kind='player_book' AND basis='recorded' AND available BETWEEN ? AND ? ORDER BY available,batch,revision",
            (EXCHANGE, lo, hi),
        ):
            require(digest(body) == h, "receipt integrity")
            records[event, subject] = [(epoch(at), json.loads(body))]
    return records


def freeze(records, games, t):
    books = {}
    for tag, g in games.items():
        if g["tip"] < t + 600:
            continue
        for series, stat in SERIES.items():
            group = records.get((g["event"], series), [])
            j = bisect_right(group, t - 15, key=lambda v: v[0]) - 1
            if j < 0:
                continue
            at, r = group[j]
            require(
                epoch(r["published_at"])
                <= epoch(r["received_at"])
                <= epoch(r["ready_at"])
                <= at
                <= t - 15,
                "receipt clock",
            )
            if (
                r["withdrawn"]
                or epoch(r["published_at"]) < t - 120
                or epoch(r["value"]["expires_at"]) <= t
            ):
                continue
            require(
                r["value"]["stat"] == stat
                and r["subject"] == series
                and r["event_id"] == g["event"],
                "wrong question",
            )
            books[series + "-" + tag] = dict(
                hash=digest(canonical(r)), at=at, quotes=r["value"]["quotes"]
            )
    return books


def commit(books, t, model, folder, clock=time.time):
    temp = folder / f"{t}.tmp"
    dest = folder / f"{t}.json"
    now = clock()
    if not t - 15 <= now < t:
        return False
    row = dict(t=t, model=model, captured=now, books=books)
    with temp.open("w") as f:
        f.write(canonical(dict(row, hash=digest(canonical(row)))))
        f.flush()
        os.fsync(f.fileno())
    if clock() >= t:
        temp.unlink()
        return False
    os.link(temp, dest)
    temp.unlink()
    return True


def restore(folder, games, t, model, records):
    path = folder / f"{t}.json"
    if not path.exists():
        return None
    row = json.loads(path.read_text())
    h = row.pop("hash")
    require(
        digest(canonical(row)) == h
        and row["model"] == model
        and row["t"] == t
        and t - 15 <= row["captured"] < t
        and path.stat().st_mtime < t,
        "snapshot drift",
    )
    expected = freeze(records, games, t)
    require(row["books"] == expected, "frozen state mismatch")
    return expected


def grade(games, times, pin, folder, fetch):
    records, meta = ledger(games)
    snapshots = {t: restore(folder, games, t, pin["model"], records) for t in times}
    rows, coverage = sample(fetch, games)
    cat = Catalog(ROOT.parent / "nba", 2027)
    keys = {k for r in rows for k, _ in r["legs"]}
    spec = {m["ticker"]: question(m, games, cat) for m in definitions(fetch, keys)}
    quotes = {}
    for row in rows:
        t = row["cut"]
        for key, _ in row["legs"]:
            event = key.rsplit("-", 2)[0]
            book = (snapshots[t] or {}).get(event)
            if not book or key not in book["quotes"] or not spec[key]["player"]:
                continue
            if spec[key]["opened"] > t - 15:
                continue
            pid, line, yes, no = book["quotes"][key]
            require(
                pid == spec[key]["player"] and line + 0.5 == spec[key]["strike"],
                "contract mismatch",
            )
            quotes[t, key] = item(spec[key], 0.5 * (1 + yes - no), yes + no - 1)
    with np.load(ARTIFACT) as f:
        density = dict(f)
    scored, counts = assess(rows, quotes, spec, density)
    return dict(
        pin=pin,
        receipts=meta,
        coverage=coverage,
        observations=counts,
        summary=describe(scored),
        missed=[t for t in times if snapshots[t] is None],
        raw=fetch.hashes,
        scored=scored,
    )


def run(record=False, replay=False):
    games, times, pin = setup()
    print(pin, flush=True)
    if not (record or replay):
        return
    require(pin == json.loads((HERE / "pilot.json").read_text()), "unregistered pilot")
    DEST.mkdir(exist_ok=True, parents=True)
    with (DEST / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if replay:
            os.environ["STATSEYE_OFFLINE"] = "1"
            result = grade(games, times, pin, DEST, Cache())
            require(result == json.loads((DEST / "grade.json").read_text()), "grade drift")
            print("verified")
            return
        require(time.time() < END and not (DEST / "grade.json").exists(), "expired trial")
        errors = []

        def status(done=False):
            write(
                DEST / "status.json",
                dict(
                    pid=os.getpid(),
                    model=pin["model"],
                    at=stamp(datetime.now(UTC)),
                    windows=len(times),
                    saved=sum((DEST / f"{t}.json").exists() for t in times),
                    complete=done,
                    errors=errors,
                ),
            )

        def wait(target):
            while time.time() < target:
                status()
                time.sleep(max(0, min(90, target - time.time())))

        for t in times:
            wait(t - 15)
            if not (DEST / f"{t}.json").exists():
                try:
                    if time.time() >= t or not commit(
                        freeze(recent(t), games, t), t, pin["model"], DEST
                    ):
                        errors.append([t, "missed cutoff"])
                except Exception as exc:
                    errors.append([t, str(exc)[:200]])
        wait(END)
        try:
            require(pin == setup()[2], "pilot code drift")
            os.environ["STATSEYE_OFFLINE"] = "0"
            result = grade(games, times, pin, DEST, Cache())
            write(DEST / "grade.json", result)
        except Exception as exc:
            errors.append(["grade", str(exc)[:200]])
            status()
            raise
        status(True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--record", action="store_true")
    group.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    run(args.record, args.replay)
