"""W476–478. A bounded local subscriber for the December 14 paper study."""

import base64
import fcntl
import hashlib
import json
import os
import shutil
import sys
import time
import traceback
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.edge.live import Decisions
from research.halftime import pilot
from research.rotation.pilot import state
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import BASE
from statseye.journal import Journal

HERE = Path(__file__).parent
DIR = Path(".data/capacity/20261214")
DB = DIR / "depth.sqlite"
PLAN = "e68d898cf13672e78ce719777f00b2b9e97c4c4e67a9add89e5012cc51671b83"
PIN = "0b09272aba8c09194708dc19088cf834101aab5b16175f806ce0a3077c705b30"
START = int(datetime(2026, 12, 14, 16, 15, tzinfo=UTC).timestamp())
END = START + 275 * 60
STOP = int(datetime(2026, 12, 15, 5, 15, tzinfo=UTC).timestamp())
DELAYS = (2, 10, 40, 120, 300)
ARMS = ("independent", "informed", "fallback")
LIMIT = 8 << 20


def slate():
    require(
        checksum(HERE / "plan.md") == PLAN and checksum(HERE / "slate.json") == PIN,
        "protocol drift",
    )
    return json.loads((HERE / "slate.json").read_text())


def identity():
    return digest(canonical([PLAN, PIN, BASE, checksum(Path(__file__))]))


def stamp_at(t):
    return stamp(datetime.fromtimestamp(t, UTC))


def pregame(source, calendar, slot):
    events = sorted(calendar["events"])
    event = events[slot % len(events)]
    at = START + 60 * slot
    require(START <= at < END, "wrong slot")
    row = next(
        source.rows(
            "AND event=? AND starts=? AND issued>=? AND issued<? ORDER BY issued,id LIMIT 1",
            (event, calendar["events"][event], stamp_at(at), stamp_at(at + 60)),
        ),
        None,
    )
    if row is None:
        return None
    finished = instant(row["finished"]).timestamp()
    require(
        row["event"] == event
        and row["starts"] == calendar["events"][event]
        and at <= finished < at + 60
        and instant(row["cutoff"]).timestamp() <= finished,
        "invalid issue",
    )
    lines = []
    for r in row["lines"]:
        if r["kind"] != "prop" or r["width"] > 0.010000001:
            continue
        w = r["width"] / 2
        asks = [round(r["mid"] + w, 8), round(1 - r["mid"] + w, 8)]
        require(abs(asks[0] / sum(asks) - r["price"]) < 1e-9, "price drift")
        lines.append(
            dict(
                key=r["key"],
                pid=r["player"],
                stat=r["stat"],
                strike=r["line"] + 0.5,
                asks=asks,
                expires=instant(r["expires"]).timestamp(),
                forecasts={k: r[k] for k in ARMS},
            )
        )
    return origin("pregame", str(slot), event, finished, digest(canonical(row)), lines)


def halftime(entry, calendar):
    row = entry.payload
    require(
        entry.kind == "halftime"
        and row["event"] == entry.key
        and instant(calendar["events"][entry.key]).timestamp() == row["tip"]
        and row["cut"] <= row["finished"] <= row["cut"] + 15,
        "wrong halftime issue",
    )
    lines = [
        dict(
            key=r["key"],
            pid=r["pid"],
            strike=r["strike"],
            stat="pts",
            asks=r["asks"],
            forecasts={"quarter": r["quarter"]},
            expires=None,
        )
        for r in row["lines"]
        if r["width"] <= 0.010000001
    ]
    return origin("halftime", entry.key, entry.key, row["finished"], entry.head, lines)


def origin(phase, tag, event, finished, parent, lines):
    require(len(set(r["key"] for r in lines)) == len(lines), "duplicate ticker")
    for r in lines:
        require(
            r["key"].startswith("KXNBA")
            and len(r["key"]) <= 200
            and all(0 < v < 1 for v in r["asks"])
            and 1 - 1e-9 <= sum(r["asks"]) <= 1.010000001
            and all(0 <= v <= 1 for v in r["forecasts"].values())
            and (r["expires"] is None or r["expires"] > finished),
            "invalid offer",
        )
    return dict(
        key=phase + "-" + tag,
        event=event,
        phase=phase,
        finished=finished,
        parent=parent,
        lines=sorted(lines, key=lambda r: r["key"]),
    )


def request_spec(issue, h):
    require(h in DELAYS, "unsupported delay")
    target = issue["finished"] + h
    keys = [
        r["key"]
        for r in issue["lines"][:100]
        if h == 300 or r["expires"] is None or r["expires"] > target
    ]
    return dict(
        key=issue["key"] + "-" + str(h), issue=issue["key"], target=target, delay=h, keys=keys
    )


def fetch(keys):
    require(
        os.environ.get("STATSEYE_OFFLINE") != "1" and 0 < len(keys) <= 100,
        "offline or invalid batch",
    )
    url = BASE + "/orderbooks?" + urlencode({"tickers": keys}, doseq=True)
    with urlopen(url, timeout=3) as response:
        raw = response.read(LIMIT + 1)
        received = time.time()
        require(len(raw) <= LIMIT, "oversize book")
        return raw, received, response.headers.get("Date")


def attempt(spec, append, receive=fetch, clock=time.time):
    due = spec["target"]
    t = clock()
    if t < int(due) + 1.05:
        return
    key = spec["key"]
    code = "expired or empty" if not spec["keys"] else "late" if t >= due + 5 else "reserved"
    append("attempt", key, dict(spec, at=t, state=code))
    if code != "reserved":
        return
    start = clock()
    row = dict(start=start)
    try:
        require(t <= start < due + 5, "missed window")
        raw, end, server = receive(spec["keys"])
        row.update(
            received=end,
            server=server,
            sha=hashlib.sha256(raw).hexdigest(),
            body=base64.b64encode(raw).decode("ascii"),
        )
    except Exception as e:
        row.update(error=str(e)[:180], received=clock())
    append("response", key, row)


class Inventory:
    def __init__(self, journal):
        self.journal = journal
        self.head = journal.initial
        self.issues = {}
        self.attempts = {}
        self.responses = {}
        for e in journal.replay():
            self.add(e.kind, e.key, e.payload)
            self.head = e.head

    def add(self, kind, key, row):
        store = {"issue": self.issues, "attempt": self.attempts, "response": self.responses}[kind]
        require(key not in store, "duplicate record")
        if kind == "issue":
            require(key == row["key"], "miskeyed issue")
        elif kind == "attempt":
            spec = request_spec(self.issues[row["issue"]], row["delay"])
            require(
                key == spec["key"] and all(row[k] == v for k, v in spec.items()), "changed spec"
            )
        else:
            require(self.attempts[key]["state"] == "reserved", "unexpected response")
        store[key] = row

    def append(self, kind, key, row):
        self.head = self.journal.append(kind, key, row, after=self.head)
        self.add(kind, key, row)


class Recorder:
    def __init__(self, stack):
        self.calendar = slate()
        self.version = identity()
        self.feed = stack.enter_context(closing(Decisions(self.calendar["pregame"])))
        self.parent = stack.enter_context(
            Journal(pilot.DEST, self.calendar["halftime"], read_only=True)
        )
        self.watch = stack.enter_context(closing(read_db(pilot.DEST)))
        self.log = Inventory(stack.enter_context(Journal(DB, self.version)))
        self.seen = -1
        self.opening = min(instant(v).timestamp() for v in self.calendar["events"].values()) + 2700
        self.jobs = {}
        for row in self.log.issues.values():
            self.schedule(row)

    def schedule(self, row):
        if row is None:
            return
        key = row["key"]
        if key not in self.log.issues:
            self.log.append("issue", key, row)
        else:
            require(row == self.log.issues[key], "changed issue")
        for h in DELAYS:
            spec = request_spec(row, h)
            if spec["key"] not in self.log.attempts:
                self.jobs[spec["key"]] = spec

    def cycle(self):
        t = time.time()
        require(
            shutil.disk_usage(DIR).free > 3 * (1 << 30) and DB.stat().st_size < (1 << 30),
            "disk limit",
        )
        if START <= t < END + 60:
            slot = int((t - START) // 60)
            for s in (slot - 1, slot):
                if 0 <= s < (END - START) // 60 and "pregame-" + str(s) not in self.log.issues:
                    self.schedule(pregame(self.feed, self.calendar, s))
        if t >= self.opening:
            n = self.watch.execute("SELECT count(*) FROM journal_entries").fetchone()[0]
            require(n >= self.seen, "truncated parent")
            if n != self.seen:
                for entry in self.parent.replay():
                    self.schedule(halftime(entry, self.calendar))
                self.seen = n
        for k, spec in sorted(self.jobs.items(), key=lambda item: item[1]["target"]):
            if time.time() < int(spec["target"]) + 1.05:
                break
            if k not in self.log.attempts:
                attempt(spec, self.log.append)
            if k in self.log.attempts:
                del self.jobs[k]
            # Return to check for new forecasts after each network request.
            break

    def run(self):
        last = 0
        while True:
            error = None
            try:
                self.cycle()
            except Exception as exc:
                traceback.print_exc()
                error = str(exc)[:160]
            now = time.time()
            if error or now - last >= 10 or now >= STOP:
                last = now
                state(
                    DIR / "status.json",
                    dict(
                        at=now,
                        start=START,
                        stop=STOP,
                        pid=os.getpid(),
                        error=error,
                        completed=now >= STOP,
                        trial=self.version,
                        head=self.log.head,
                        issues=len(self.log.issues),
                        attempts=len(self.log.attempts),
                        responses=len(self.log.responses),
                        failures=sum("error" in x for x in self.log.responses.values()),
                        waiting=len(self.jobs),
                    ),
                )
            if now >= STOP:
                return
            if error:
                delay = 3
            elif now < START:
                delay = min(60, START - now)
            elif END + 310 < now < self.opening and not self.jobs:
                delay = min(60, self.opening - now)
            else:
                delay = 0.25
            time.sleep(max(0.02, min(delay, STOP - now)))


def main():
    require(
        sys.argv[1:] == ["record"]
        and os.environ.get("STATSEYE_OFFLINE") != "1"
        and time.time() < STOP,
        "inactive",
    )
    DIR.mkdir(exist_ok=True, parents=True)
    with ExitStack() as stack:
        lock = stack.enter_context((DIR / "lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        Recorder(stack).run()


if __name__ == "__main__":
    main()
