"""Single network owner for the two bounded NBA in-game receipt journals."""

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import time
from collections import Counter
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import receipts as half
from research.realtime import receipt as game

ROOT = Path(".data/receipts") / game.DAY
PARENTS = {"half": half.DB, "game": game.DB}
FIXTURES = "83bf2a4302217a550754f39749b33d1113035c6af62b7927b8a6c2ddf05b543c"
PERIOD = 30
COLUMNS = "source,url,start,received,server,sha,body,error"


def fixtures():
    require(
        checksum(game.TRIAL) == FIXTURES
        and checksum(game.HERE / "receipt.md") == game.PLAN
        and checksum(half.HERE / "receipts.md") == half.PLAN,
        "changed source protocol",
    )
    rows = json.loads(game.TRIAL.read_text())["rows"]
    require(all(r["tip"] % PERIOD == 0 for r in rows.values()), "cycle alignment")
    return rows


def windows(rows):
    tips = [r["tip"] for r in rows.values()]
    return {
        "half": (min(tips) + 2700, max(tips) + 6000),
        "game": (min(tips) + 5400, max(tips) + 14400),
    }


def schedule(rows, at):
    """A physical request is keyed by its endpoint in one 30-second cycle."""
    winners = game.active(rows, at)
    points = {k for k, g in rows.items() if half.active(g, at)}
    if winners:
        yield "prices", game.market_url(winners), ("game",)
    # Give the tighter halftime window priority. Keep each play ahead of
    # its own points response and the winner snapshot before all plays.
    for key in sorted(winners.keys() | points, key=lambda k: (k not in points, k)):
        targets = tuple(
            name for name, group in (("half", points), ("game", winners)) if key in group
        )
        yield key, game.ESPN + "summary?event=" + key, targets
        if key in points:
            yield "prices", half.url(rows[key]), ("half",)


@contextmanager
def owner(root, paths):
    """Exclude both legacy writers, including across logout/restart races."""
    with ExitStack() as stack:
        root.mkdir(exist_ok=True, parents=True)
        for name in ("half", "game"):
            path = paths[name]
            require(path.is_file(), "expected an initialized receipt journal")
            lock = stack.enter_context((path.parent / "lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = stack.enter_context(closing(game.connect(root / "requests.sqlite")))
        for name in ("half", "game"):
            db.execute(f"ATTACH DATABASE ? AS {name}", (str(paths[name]),))
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS cycles(slot INTEGER PRIMARY KEY, started REAL NOT NULL,
                finished REAL, planned INTEGER NOT NULL, missed INTEGER);
            CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY REFERENCES receipts,
                slot INTEGER NOT NULL REFERENCES cycles, half_id INTEGER UNIQUE, game_id INTEGER UNIQUE,
                CHECK(half_id IS NOT NULL OR game_id IS NOT NULL));
        """)
        yield db


def validate(db, rows):
    """Read all three journals on one connection. Detect torn cross-WAL commits."""
    require(not db.in_transaction, "verification during write")
    db.execute("BEGIN")
    try:
        for name in ("half", "game"):
            count = db.execute(f"SELECT count(*) FROM {name}.receipts").fetchone()[0]
            linked = db.execute(f"SELECT count({name}_id) FROM links").fetchone()[0]
            require(count == linked, "unlinked legacy observations")
            match = " AND ".join(f"r.{k} IS s.{k}" for k in COLUMNS.split(","))
            present = db.execute(f"""SELECT count(*) FROM links l JOIN main.receipts r ON l.id=r.id
                JOIN {name}.receipts s ON s.id=l.{name}_id WHERE {match}""").fetchone()[0]
            require(present == count, "receipt projection drift")
        count = shared = 0
        prior = 0
        for key, url, start, received, sha, body, slot, h, g in db.execute("""
             SELECT source,url,start,received,sha,body,slot,half_id,game_id FROM main.receipts
             LEFT JOIN links USING(id) ORDER BY id"""):
            require(
                slot is not None and slot <= start < slot + PERIOD and prior <= start <= received,
                "unlinked or out-of-order receipt",
            )
            prior = received
            require(hashlib.sha256(gzip.decompress(body)).hexdigest() == sha, "payload mismatch")
            destinations = tuple(n for n, i in (("half", h), ("game", g)) if i is not None)
            require((key, url, destinations) in schedule(rows, start), "receipt outside window")
            count += 1
            shared += int(len(destinations) > 1)
        return dict(observations=count, shared=shared, deliveries=count + shared)
    finally:
        db.rollback()


def deliver(db, slot, key, url, targets, request, clock):
    # Use the original intake, including its error handling, hash and
    # compression. Publish exact copies to the frozen downstream readers.
    with closing(game.connect(":memory:")) as staging:
        if not slot <= clock() < slot + PERIOD:
            return False, None
        error = game.capture(staging, key, url, request=request, clock=clock)
        fields = staging.execute(f"SELECT {COLUMNS} FROM receipts").fetchone()
    ids = {}
    with db:
        src = db.execute(
            f"INSERT INTO main.receipts ({COLUMNS}) VALUES (?,?,?,?,?,?,?,?)", fields
        ).lastrowid
        for name in targets:
            require(name in ("half", "game"), "unexpected destination")
            ids[name] = db.execute(
                f"""INSERT INTO {name}.receipts ({COLUMNS})
                SELECT {COLUMNS} FROM main.receipts WHERE id=?""",
                (src,),
            ).lastrowid
        db.execute(
            "INSERT INTO links VALUES (?,?,?,?)", (src, slot, ids.get("half"), ids.get("game"))
        )
    return True, error


class Transport:
    """Throttle the affected host only. No retries or stale cached responses."""

    def __init__(self, request=game.receive, clock=time.time):
        self.request, self.clock = request, clock
        self.until = {}

    def __call__(self, url):
        host = urlsplit(url).netloc
        if self.clock() < self.until.get(host, 0):
            raise OSError("host cooling down after HTTP 429")
        try:
            return self.request(url)
        except HTTPError as exc:
            if exc.code == 429:
                delay = (exc.headers or {}).get("Retry-After", "")
                self.until[host] = self.clock() + max(
                    PERIOD, int(delay) if delay.isdecimal() else PERIOD
                )
            raise


def cycle(db, rows, request, *, clock=time.time, sleep=time.sleep):
    now = clock()
    slot = int(now // PERIOD) * PERIOD
    tasks = list(schedule(rows, now))
    if not tasks:
        return None
    with db:
        saved = db.execute(
            "INSERT OR IGNORE INTO cycles(slot,started,planned) VALUES (?,?,?)",
            (slot, now, len(tasks)),
        ).rowcount
    if not saved:
        return None
    counts = Counter()
    errors = {"half": {}, "game": {}}
    for i, (key, url, targets) in enumerate(tasks):
        if i:
            sleep(0.4)
        start = clock()
        if not slot <= start < slot + PERIOD:
            break
        if (key, url, targets) not in schedule(rows, start):
            continue
        sent, error = deliver(db, slot, key, url, targets, request, clock)
        if not sent:
            break
        counts["requests"] += 1
        counts["shared"] += int(len(targets) > 1)
        for name in targets:
            counts[name] += 1
            if error:
                errors[name][url] = error[:250]
    missed = len(tasks) - counts["requests"]
    with db:
        db.execute("UPDATE cycles SET finished=?,missed=? WHERE slot=?", (clock(), missed, slot))
    return dict(slot=slot, planned=len(tasks), missed=missed, counts=dict(counts), errors=errors)


def coverage(db, rows, at):
    intervals = windows(rows)
    start = min(v[0] for v in intervals.values())
    end = min(int(at // PERIOD) * PERIOD, max(v[1] for v in intervals.values()))
    slots = {
        r[0]: r[1:]
        for r in db.execute("SELECT slot,finished,missed FROM cycles WHERE slot<?", (end,))
    }
    missed = []
    partial = []
    for t in range(start, end, PERIOD):
        if not any(schedule(rows, t)):
            continue
        if t not in slots:
            missed.append(t)
        elif slots[t][0] is None or slots[t][1]:
            partial.append(t)
    return dict(missed_slots=missed, incomplete_slots=partial)


def status(root, paths, rows, at, report, problem=None):
    bounds = windows(rows)
    for name, (start, stop) in bounds.items():
        active = report and report["counts"].get(name)
        state = "closed" if at >= stop else ("recording" if active else "waiting")
        write(
            paths[name].parent / "status.json",
            dict(
                at=at,
                state=problem or state,
                start=start,
                stop=stop,
                pid=os.getpid(),
                errors=report["errors"][name] if report else {},
                owner="shared",
            ),
        )
    write(
        root / "status.json",
        dict(
            pid=os.getpid(),
            at=at,
            stop=max(t[1] for t in bounds.values()),
            code=checksum(Path(__file__)),
            error=problem,
            cycle=report,
        ),
    )


def run():
    require(os.getenv("STATSEYE_OFFLINE") != "1", "offline mode")
    rows = fixtures()
    bounds = windows(rows)
    stop = max(t[1] for t in bounds.values())
    request = Transport()
    with owner(ROOT, PARENTS) as db:
        validate(db, rows)
        initial = checksum(Path(__file__))
        written = set()
        while True:
            t = time.time()
            problem = None
            if shutil.disk_usage(ROOT).free < 3 * (1 << 30) or any(
                p.stat().st_size > 1 << 30 for p in (*PARENTS.values(), ROOT / "requests.sqlite")
            ):
                problem = "disk limit"
            if checksum(Path(__file__)) != initial:
                problem = "source changed"
            if problem:
                status(ROOT, PARENTS, rows, t, None, problem)
                return
            report = cycle(db, rows, request) if t < stop else None
            at = time.time()
            status(ROOT, PARENTS, rows, at, report)
            for name, (_, end) in bounds.items():
                if at >= end and name not in written:
                    try:
                        (half if name == "half" else game).main("audit")
                    except Exception as exc:
                        write(
                            ROOT / (name + "-audit-error.json"), dict(at=at, error=str(exc)[:300])
                        )
                        print("audit error", name, repr(exc), flush=True)
                    written.add(name)
            if at >= stop:
                write(ROOT / "audit.json", dict(**validate(db, rows), **coverage(db, rows, at)))
                return
            wait = (int(at // PERIOD) + 1) * PERIOD - time.time()
            time.sleep(max(0.05, wait))


def inspect(paths, root):
    """Read-only cross-journal verification. Never take the worker locks here."""
    with closing(
        sqlite3.connect((root / "requests.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for name in ("half", "game"):
            db.execute(
                f"ATTACH DATABASE ? AS {name}", (paths[name].resolve().as_uri() + "?mode=ro",)
            )
        rows = fixtures()
        return dict(**validate(db, rows), **coverage(db, rows, time.time()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "audit", "plan"))
    action = parser.parse_args().action
    if action == "record":
        run()
    elif action == "audit":
        print(json.dumps(inspect(PARENTS, ROOT)))
    else:
        rows = fixtures()
        bounds = windows(rows)
        schedule_counts = Counter()
        for t in range(bounds["half"][0], bounds["game"][1], PERIOD):
            for _, _, targets in schedule(rows, t):
                schedule_counts["planned"] += 1
                schedule_counts["shared"] += int(len(targets) > 1)
        print(json.dumps(dict(windows=bounds, **schedule_counts)))
