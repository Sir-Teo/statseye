"""W316. Retrieve the earlier season from the historical candle endpoint."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock

from research.arena.data import checksum, require
from research.combinations.source import write
from research.prior.archive import Cache

from .acquire import HERE, ROOT, get, identity, schedule

PLAN = "67c8f54ae8802dca763edb37b81409277bf452953b83ca9a3e1a4a5789193d39"


class Pace:
    def __init__(self):
        self.lock = Lock()
        self.next = 0.0

    def wait(self):
        with self.lock:
            time.sleep(max(0.0, self.next - time.monotonic()))
            self.next = time.monotonic() + 0.34


def games(rows):
    pace = Pace()

    def fetch(key):
        if not (ROOT / "plays" / (key + ".gz")).exists():
            pace.wait()
        pin = {}
        return get(key, pin), pin

    def batch(day):
        board, pins = fetch(day)
        for event, r in rows.items():
            if r["day"] != day:
                continue
            options = [
                e for e in board["events"] if identity(e) == dict(home=r["home"], away=r["away"])
            ]
            if len(options) != 1:
                print("unmatched", event, r["ticker"], flush=True)
                continue
            e = options[0]
            r.update(id=e["id"], start=int(datetime.fromisoformat(e["date"]).timestamp()))
            j, h = fetch(r["id"])
            require(j["header"]["id"] == r["id"], "summary mismatch")
            pins.update(h)
        return pins

    (ROOT / "plays").mkdir(exist_ok=True, parents=True)
    pins = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, v in enumerate(pool.map(batch, sorted({r["day"] for r in rows.values()}))):
            pins.update(v)
            if i % 5 == 0:
                print(i, len(pins), flush=True)
    return dict(pins=pins, rows=rows)


def bars(rows):
    pace = Pace()
    folder = ROOT / "earlier"

    def fetch(r):
        t = r["tip"]
        c = Cache(folder, delay=0.34)
        # During collection use a shared request interval across worker threads.
        import os

        if os.getenv("STATSEYE_OFFLINE") != "1":
            pace.wait()
        j = c.get(
            "/" + r["ticker"] + "/candlesticks", start_ts=t, end_ts=t + 14400, period_interval=1
        )
        require(j["ticker"] == r["ticker"], "wrong ticker")
        return c.hashes

    pins = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, v in enumerate(pool.map(fetch, rows.values())):
            pins.update(v)
            if i % 40 == 0:
                print(i, len(pins), flush=True)
    return dict(pins=pins)


def run(stage):
    require(checksum(HERE / "previous.md") == PLAN, "protocol drift")
    rows = schedule(2026)
    result = {"games": games, "bars": bars}[stage](rows)
    out = ROOT / ("previous_" + stage + ".json")
    write(out, dict(plan=PLAN, **result))
    print(len(result["pins"]), flush=True)


if __name__ == "__main__":
    run(sys.argv[1])
