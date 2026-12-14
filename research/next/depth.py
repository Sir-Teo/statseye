"""Public prices and visible depth. Isolated from forecasting and settlement."""

import argparse
import gzip
import hashlib
import json
import os
import time
from contextlib import closing
from datetime import datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from research.arena.data import require
from research.edge.capture import endpoints, epoch, read_db, schedule
from research.edge.live import Decisions
from research.race.models import ROOT as RACE
from statseye.exchange import BASE
from statseye.nba_feeds import ET, Catalog

ROOT = Path(".data/next")
BOOKS = "15,30,68,69,71,75,79,123"


def levels(book):
    """Return ascending executable ask ladders for YES and NO respectively."""

    def invert(rows):
        out = []
        seen = set()
        for price, qty in rows:
            p = round(1 - float(price), 6)
            q = float(qty)
            require(isfinite(q) and q > 0 and 0 < p < 1 and p not in seen, "invalid depth")
            seen.add(p)
            out.append((p, q))
        return sorted(out)

    yes, no = invert(book["no_dollars"]), invert(book["yes_dollars"])
    require(not (yes and no and yes[0][0] + no[0][0] < 1 - 1e-8), "crossed depth")
    return yes, no


def walk(ladder, size, limit=1.0):
    require(size > 0 and 0 < limit <= 1, "invalid request")
    cost = filled = 0.0
    for p, qty in ladder:
        if p > limit + 1e-9:
            break
        take = min(size - filled, qty)
        cost += p * take
        filled += take
        if filled >= size - 1e-9:
            break
    return dict(quantity=filled, full=filled >= size - 1e-9, mean=cost / filled if filled else None)


def request(url, kind, **meta):
    row = dict(kind=kind, url=url, start=time.time(), **meta)
    try:
        with urlopen(url, timeout=8) as f:
            raw = f.read(12 << 20)
            row.update(
                received=time.time(), source=parsedate_to_datetime(f.headers["Date"]).timestamp()
            )
        json.loads(raw)
        sha = hashlib.sha256(raw).hexdigest()
        path = ROOT / "raw" / (sha + ".gz")
        if not path.exists():
            temp = path.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(raw, compresslevel=2, mtime=0))
            temp.replace(path)
        row["sha"] = sha
        require(0 <= row["received"] - row["source"] <= 120, "response age")
    except Exception as exc:
        row["error"] = str(exc)[:240]
    with (ROOT / "tape.jsonl").open("a") as f:
        print(json.dumps(row), file=f)
    return row


def tick(codes, trial, refresh):
    with closing(read_db()) as db:
        current = schedule(db)
    days = set()
    results = []
    with closing(Decisions(trial)) as store:
        for e, s in current.items():
            tip = epoch(s["starts_at"])
            if s["status"] != "scheduled" or not 0 < tip - time.time() <= 10800:
                continue
            tag = endpoints(s, codes)["winner"].split("=")[-1]
            days.add(datetime.fromtimestamp(tip, ET).strftime("%Y%m%d"))
            row = store.latest(e)
            keys = {tag + "-" + tag[-3:]}
            if (
                row
                and row["starts"] == s["starts_at"]
                and row["teams"] == s["participants"]
                and 0 <= time.time() - epoch(row["finished"]) < 210
            ):
                keys.update(
                    r["key"]
                    for r in row["lines"]
                    if r["kind"] == "prop" and epoch(r["expires"]) > time.time()
                )
            for i in range(0, len(keys), 80):
                batch = sorted(keys)[i : i + 80]
                url = BASE + "/orderbooks?" + urlencode({"tickers": batch}, doseq=True)
                results.append(request(url, "depth", event=e, tip=tip, keys=batch))
    if refresh:
        for day in sorted(days):
            results.append(
                request(
                    "https://api.actionnetwork.com/web/v2/scoreboard/nba?date="
                    + day
                    + "&bookIds="
                    + BOOKS,
                    "books",
                    day=day,
                )
            )
    return dict(
        at=time.time(),
        pid=os.getpid(),
        requested=sum(len(r.get("keys", [])) for r in results),
        errors=[r["error"] for r in results if "error" in r],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", type=epoch)
    args = parser.parse_args()
    (ROOT / "raw").mkdir(parents=True, exist_ok=True)
    codes = {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    refresh = 0
    while not args.until or time.time() < args.until:
        start = time.time()
        try:
            status = tick(codes, trial, start >= refresh)
            if start >= refresh:
                refresh = start + 90
        except Exception as err:
            status = dict(at=start, errors=[str(err)])
        temp = ROOT / "status.tmp"
        temp.write_text(json.dumps(status))
        temp.replace(ROOT / "status.json")
        print(status, flush=True)
        if not args.until:
            break
        time.sleep(max(0, min(30 - time.time() + start, args.until - time.time())))


if __name__ == "__main__":
    main()
