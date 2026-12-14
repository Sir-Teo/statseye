"""W321. One NBA slate, local receipt timestamps and immutable raw snapshots."""

import fcntl
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.exchange import BASE
from statseye.feedclock import FeedClock

from .acquire import ESPN, ET, HERE, ROOT, identity

DAY = "20261214"
PLAN = "1d3286ce82aea86ac39081b346a76cc4309ad8c83fc141ba2da21e1b5a9a71c4"
DIRECTORY = ROOT / DAY
TRIAL = HERE / "trial.json"
DB = DIRECTORY / "receipts.sqlite"
MAX_BYTES = 8 << 20


def market_url(rows):
    names = sorted(k for game in rows.values() for k in game["markets"])
    return BASE + "?" + urlencode(dict(tickers=",".join(names), limit=100))


def receive(url):
    require(os.environ.get("STATSEYE_OFFLINE") != "1", "offline")
    with urlopen(url, timeout=8) as f:
        raw = f.read(MAX_BYTES + 1)
        end = time.time()
        require(len(raw) <= MAX_BYTES, "oversize response")
        return raw, end, f.headers.get("Date")


def prepare():
    raw, at, _ = receive(ESPN + "scoreboard?dates=" + DAY)
    rows = {}
    for event in json.loads(raw)["events"]:
        tip = datetime.fromisoformat(event["date"]).astimezone(ET)
        teams = identity(event)
        require(tip.strftime("%Y%m%d") == DAY and at < tip.timestamp(), "outside trial")
        tag = "KXNBAGAME-26DEC14" + teams["away"] + teams["home"]
        rows[event["id"]] = dict(
            teams,
            tip=int(tip.timestamp()),
            markets=[tag + "-" + teams[k] for k in ("home", "away")],
        )
    require(len(rows) == 11, "unexpected fixture count")
    body, _, _ = receive(market_url(rows))
    names = sorted(k for game in rows.values() for k in game["markets"])
    require(
        len(set(names)) == 22 and names == sorted(r["ticker"] for r in json.loads(body)["markets"]),
        "missing or duplicate contract",
    )
    write(
        DIRECTORY / "trial.json",
        dict(plan=PLAN, board=hashlib.sha256(raw).hexdigest(), at=at, rows=rows),
    )


def active(rows, at):
    return {k: v for k, v in rows.items() if 5400 <= at - v["tip"] < 14400}


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(
        "CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY, source TEXT, url TEXT, start REAL, received REAL, server TEXT, sha TEXT, body BLOB, error TEXT)"
    )
    return db


def capture(db, key, url, request=receive, clock=time.time):
    start = clock()
    raw = b""
    server = error = None
    try:
        raw, received, server = request(url)
        require(received >= start, "clock regression")
        j = json.loads(raw)
        if key == "prices":
            require(isinstance(j["markets"], list) and not j.get("cursor"), "partial response")
        else:
            require(j["header"]["id"] == key and isinstance(j["plays"], list), "wrong summary")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        received = clock()
        error = repr(exc)
    with db:
        db.execute(
            "INSERT INTO receipts VALUES(NULL,?,?,?,?,?,?,?,?)",
            (
                key,
                url,
                start,
                received,
                server,
                hashlib.sha256(raw).hexdigest(),
                gzip.compress(raw, compresslevel=1, mtime=0),
                error,
            ),
        )
    return error


def record(rows):
    start = min(r["tip"] for r in rows.values()) + 5400
    stop = max(r["tip"] for r in rows.values()) + 14400
    with (DIRECTORY / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = connect(DB)
        while time.time() < stop:
            at = time.time()
            batch = active(rows, at)
            if not batch:
                write(
                    DIRECTORY / "status.json", dict(state="waiting", start=start, stop=stop, at=at)
                )
                time.sleep(max(1, min(120, start - at if at < start else 30)))
                continue
            if shutil.disk_usage(DIRECTORY).free < 3 * (1 << 30):
                write(DIRECTORY / "status.json", dict(state="low disk", at=at))
                return
            errors = {"prices": capture(db, "prices", market_url(batch))}
            for key in batch:
                time.sleep(0.35)
                if key in active(batch, time.time()):
                    errors[key] = capture(db, key, ESPN + "summary?event=" + key)
            write(
                DIRECTORY / "status.json",
                dict(
                    state="recording",
                    at=at,
                    stop=stop,
                    games=list(batch),
                    errors={k: v for k, v in errors.items() if v},
                ),
            )
            time.sleep(max(1, at + 30 - time.time()))
        db.close()
        write(DIRECTORY / "status.json", dict(state="closed", at=time.time(), stop=stop))


def audit(db, rows):
    prices = []
    snapshots = 0
    last = {}
    seen = set()
    ages = []
    reversals = matched = 0
    clock = FeedClock([])
    prior = 0
    errors = 0
    for key, received, pin, body, error in db.execute(
        "SELECT source,received,sha,body,error FROM receipts ORDER BY id"
    ):
        require(received >= prior, "receipt clock regression")
        prior = received
        raw = gzip.decompress(body)
        require(hashlib.sha256(raw).hexdigest() == pin, "changed receipt")
        if error:
            errors += 1
            continue
        j = json.loads(raw)
        if key == "prices":
            valid = set()
            for r in j["markets"]:
                if r["status"] != "active" or r.get("result"):
                    continue
                try:
                    yes, no = float(r["yes_ask_dollars"]), float(r["no_ask_dollars"])
                    depth = min(float(r["yes_bid_size_fp"]), float(r["yes_ask_size_fp"]))
                except (ValueError, TypeError, KeyError):
                    continue
                if 0 < yes < 1 and 0 < no < 1 and yes + no >= 1 - 1e-9 and depth >= 1:
                    valid.add(r["ticker"])
            prices.append((received, valid))
            clock = FeedClock(t for t, _ in prices)
            continue
        else:
            require(
                identity(j["header"]) == {k: rows[key][k] for k in ("home", "away")},
                "changed teams",
            )
        snapshots += 1
        t = received
        plays = j["plays"]
        i = clock.as_of(t, max_age=60)
        matched += int(i is not None and rows[key]["markets"][0] in prices[i][1])
        seq = [
            tuple(p.get(k) for k in ("id", "homeScore", "awayScore", "wallclock")) for p in plays
        ]
        if key in last:
            reversals += seq[: len(last[key])] != last[key]
        for pid, _, _, stamp in seq:
            if (key, pid) not in seen and key in last and stamp:
                ages.append(t - datetime.fromisoformat(stamp).timestamp())
            seen.add((key, pid))
        last[key] = seq
    return dict(
        snapshots=snapshots,
        price_batches=len(prices),
        errors=errors,
        matched_home=matched,
        revisions=reversals,
        new_plays=len(ages),
        negative=sum(v < 0 for v in ages),
        age_p50_p90=np.quantile(ages, [0.5, 0.9]).tolist() if ages else None,
    )


def main(action):
    require(checksum(HERE / "receipt.md") == PLAN, "protocol drift")
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    if action == "prepare":
        prepare()
        return
    require(
        checksum(TRIAL) == "83bf2a4302217a550754f39749b33d1113035c6af62b7927b8a6c2ddf05b543c",
        "changed fixture list",
    )
    trial = json.loads(TRIAL.read_text())
    require(trial["plan"] == PLAN, "trial mismatch")
    if action == "record":
        record(trial["rows"])
        if time.time() >= max(r["tip"] for r in trial["rows"].values()) + 14400:
            main("audit")
    elif action == "audit":
        with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
            result = audit(db, trial["rows"])
        write(DIRECTORY / "audit.json", result)
        print(result)
    else:
        raise ValueError("expected prepare, record or audit")


if __name__ == "__main__":
    main(sys.argv[1])
