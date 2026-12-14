"""W352. Bounded, read-only audit of actual player-price and play receipts."""

import fcntl
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
import time
from collections import defaultdict
from math import isfinite
from urllib.parse import urlencode

from research.arena.data import checksum, require
from research.combinations.source import write
from research.realtime import receipt as source

from .archive import HERE, ROOT, marker, timestamp

PLAN = "933ae9b6446db1a0abba13e4f05ad006dc7f664b84475a437c8f49e24e57e723"
DIR = ROOT / source.DAY
DB = DIR / "receipts.sqlite"


def url(game):
    tag = game["markets"][0].rsplit("-", 1)[0].replace("KXNBAGAME-", "KXNBAPTS-")
    return source.BASE + "?" + urlencode(dict(event_ticker=tag, limit=1000))


def active(game, at):
    return 2700 <= at - game["tip"] < 6000


def snapshot(stream, t):
    for at, body in reversed(stream):
        if at < t:
            return body if t - at <= 45 else None
    return None


def resume(body):
    return (
        any(v["period"]["number"] > 2 for v in body["plays"])
        or int(
            body.get("header", {}).get("competitions", [{}])[0].get("status", {}).get("period", 0)
        )
        > 2
    )


def prefix(body):
    for i, p in enumerate(body["plays"]):
        if p["period"]["number"] == 2 and p["type"]["text"] == "End Period":
            return body["plays"][: i + 1]
    return []


def quotes(body):
    out = {}
    for r in body["markets"]:
        if r["status"] != "active" or r.get("result"):
            continue
        try:
            asks = tuple(float(r[k + "_ask_dollars"]) for k in ("yes", "no"))
            sizes = [float(r[k]) for k in ("yes_bid_size_fp", "yes_ask_size_fp")]
        except (ValueError, KeyError, TypeError):
            continue
        if (
            all(0 < p < 1 for p in asks)
            and sum(asks) >= 1 - 1e-9
            and all(isfinite(s) and s >= 1 for s in sizes)
        ):
            require(r["ticker"] not in out, "duplicate market")
            out[r["ticker"]] = asks
    return out


def assess(plays, prices):
    result = dict(plays=len(plays), prices=len(prices), state="missing")
    for received, j in plays:
        if j is None:
            continue
        if resume(j):
            return dict(result, state="already resumed")
        seq = prefix(j)
        if seq:
            at = received
            break
    else:
        return result
    cut = (int((at + 5) // 60) + 3) * 60
    ref = marker(seq)
    result.update(
        first=at,
        cut=cut,
        clock_difference=cut - ref[1] if ref else None,
        lag=at - max(timestamp(p) for p in seq) if ref else None,
        revised=any(prefix(body) != seq for ts, body in plays if ts > at and body is not None),
    )

    def book(t):
        p = snapshot(plays, t)
        b = snapshot(prices, t)
        if not p or not prefix(p) or resume(p) or not b:
            return None
        return quotes(b)

    original = book(cut)
    if original is None:
        return dict(result, state="missing at decision")
    tight = {k: v for k, v in original.items() if sum(v) <= 1.010000001}
    delays = {}
    for h in (1, 3, 5):
        later = book(cut + 60 * h)
        if later is None:
            delays[str(h)] = None
            continue
        common = tight.keys() & later.keys()
        delays[str(h)] = dict(
            common=len(common),
            yes=sum(later[k][0] <= tight[k][0] + 1e-9 for k in common),
            no=sum(later[k][1] <= tight[k][1] + 1e-9 for k in common),
        )
    return dict(result, state="paired", book=len(original), tight=len(tight), delays=delays)


def audit(db, rows):
    ids = {url(r): key for key, r in rows.items()}
    require(len(ids) == len(rows), "duplicate event")
    results = {}
    errors = 0
    db.execute("BEGIN")
    snapshots = 0
    for game in rows:
        streams = defaultdict(list)
        prev = 0
        for key, endpoint, start, at, sha, blob, error in db.execute(
            "SELECT source,url,start,received,sha,body,error FROM receipts WHERE source=? OR url=? ORDER BY id",
            (game, url(rows[game])),
        ):
            raw = gzip.decompress(blob)
            require(hashlib.sha256(raw).hexdigest() == sha and at >= prev, "receipt integrity")
            prev = at
            body = None if error else json.loads(raw)
            is_book = key == "prices"
            event = ids[endpoint] if is_book else key
            require(
                event == game and active(rows[event], start) and at >= start, "unexpected receipt"
            )
            if body and is_book:
                require(
                    all(
                        r["event_ticker"] == endpoint.split("event_ticker=")[1].split("&")[0]
                        for r in body["markets"]
                    ),
                    "different game",
                )
            streams[event, is_book].append((at, body))
            errors += int(bool(error))
            snapshots += 1
        results[game] = assess(streams[game, False], streams[game, True])
    require(
        snapshots == db.execute("SELECT count(*) FROM receipts").fetchone()[0],
        "unrecognized receipts",
    )
    return dict(plan=PLAN, errors=errors, rows=results)


def record(rows):
    start = min(r["tip"] for r in rows.values()) + 2700
    stop = max(r["tip"] for r in rows.values()) + 6000
    with (DIR / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = source.connect(DB)
        while time.time() < stop:
            at = time.time()
            games = [k for k, r in rows.items() if active(r, at)]
            if not games:
                write(DIR / "status.json", dict(state="waiting", at=at, start=start, stop=stop))
                time.sleep(max(1, min(120, start - at if at < start else 15)))
                continue
            if shutil.disk_usage(DIR).free < 3 * (1 << 30) or DB.stat().st_size > 1 << 30:
                write(DIR / "status.json", dict(state="disk limit", at=at))
                db.close()
                return
            errors = {}
            for k in games:
                for key, endpoint in (
                    (k, source.ESPN + "summary?event=" + k),
                    ("prices", url(rows[k])),
                ):
                    if active(rows[k], time.time()):
                        error = source.capture(db, key, endpoint)
                        if error:
                            errors[k + "_" + key] = error
                        time.sleep(0.4)
            write(
                DIR / "status.json",
                dict(state="recording", at=at, games=games, errors=errors, stop=stop),
            )
            time.sleep(max(1, at + 30 - time.time()))
        db.close()
        write(DIR / "status.json", dict(state="closed", at=time.time(), stop=stop))


def main(action):
    require(
        checksum(HERE / "receipts.md") == PLAN
        and checksum(source.TRIAL)
        == "83bf2a4302217a550754f39749b33d1113035c6af62b7927b8a6c2ddf05b543c",
        "changed pilot",
    )
    rows = json.loads(source.TRIAL.read_text())["rows"]
    DIR.mkdir(exist_ok=True, parents=True)
    require(action in ("record", "audit"), "expected record or audit")
    if action == "record":
        record(rows)
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
        report = audit(db, rows)
    write(DIR / "audit.json", report)
    print(report)


if __name__ == "__main__":
    main(sys.argv[1])
