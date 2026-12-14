"""One-slate, public-only paired price and player depth recorder."""

import json
import os
import time
import traceback
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from research.arena.data import checksum, require
from research.edge.capture import endpoints, epoch, read_db, schedule
from research.edge.live import Decisions
from research.execution.live import fetch, read
from research.race.models import ROOT as RACE
from research.rotation.pilot import END, START, UNTIL
from statseye.core import canonical, digest
from statseye.nba_feeds import Catalog

from .archive import HERE, ROOT, inverse
from .depth import grade, signal

FOLDER = ROOT / "dec14"


def batches(events, codes, store, trial, ts):
    for event, s in sorted(events.items()):
        tip = epoch(s["starts_at"])
        if (
            not START.timestamp() <= tip < END.timestamp()
            or s["status"] != "scheduled"
            or not 0 < tip - ts <= 5400
        ):
            continue
        tag = endpoints(s, codes)["winner"].split("=")[-1]
        home = tag + "-" + tag[-3:]
        keys = [home, inverse(home)]
        row = store.latest(event)
        identity = None
        if (
            row
            and row["starts"] == s["starts_at"]
            and row["teams"] == s["participants"]
            and 0 <= ts - epoch(row["finished"]) < 210
        ):
            identity = digest(canonical(row))
            keys.extend(
                sorted(
                    set(
                        r["key"]
                        for r in row["lines"]
                        if r["kind"] == "prop" and epoch(r["expires"]) > ts
                    )
                )
            )
        for i in range(0, len(keys), 75):
            yield dict(
                event=event,
                trial=trial,
                tip=tip,
                decision=identity,
                keys=keys[i : i + 75],
                target=int(ts // 30) * 30,
                plan=checksum(HERE / "forward.md"),
            )


def snapshot(spec, folder):
    fetch(spec, folder)
    status, books, lag = read(spec, folder)
    if status != "observed":
        return status
    receipt = spec["target"] + lag
    signals = {
        k: s
        for k, b in books.items()
        if not k.startswith("KXNBAGAME-") and (s := signal(b)) is not None
    }
    predictions = {k: [q, q + 0.1 * v, q + 0.5 * v, q + v] for k, (q, v, *_) in signals.items()}
    issued = time.time()
    live = receipt <= issued < min(receipt + 5, spec["tip"])
    path = folder / (digest(canonical(spec)) + ".issued")
    with path.open("x") as f:
        print(canonical(dict(issued=issued, prices=predictions if live else {}, live=live)), file=f)
    return "issued" if live else "late"


def replay(folder):
    events = defaultdict(list)
    counts = Counter()
    for path in sorted(folder.glob("*.attempt")):
        spec = json.loads(path.read_text())
        require(
            path.stem == digest(canonical(spec)) and spec["plan"] == checksum(HERE / "forward.md"),
            "unregistered attempt",
        )
        status, books, lag = read(spec, folder)
        counts[status] += 1
        if status != "observed":
            continue
        counts["missing"] += len(spec["keys"]) - len(books)
        counts["invalid"] += sum(b is None for b in books.values())
        record = json.loads(path.with_suffix(".json").read_text())
        ts = spec["target"] + lag
        if ts >= spec["tip"]:
            counts["after_tip"] += 1
            continue
        issued = path.with_suffix(".issued")
        start = None
        if issued.exists():
            row = json.loads(issued.read_text())
            if row["live"]:
                start = row["issued"]
                require(ts <= start < min(ts + 5, spec["tip"]), "late forecast")
                expected = {
                    k: s
                    for k, b in books.items()
                    if not k.startswith("KXNBAGAME-") and (s := signal(b)) is not None
                }
                require(
                    row["prices"]
                    == {
                        k: [q, q + 0.1 * v, q + 0.5 * v, q + v]
                        for k, (q, v, *_) in expected.items()
                    },
                    "prediction drift",
                )
                counts["forecasts"] += len(expected)
        if start is None:
            counts["unissued"] += 1
        events[spec["event"]].append(
            dict(
                at=ts,
                issued=start,
                source=record["source"],
                keys=set(spec["keys"]),
                books=books,
                tip=spec["tip"],
            )
        )
    for rows in events.values():
        rows.sort(key=lambda r: r["at"])
    return dict(counts=counts, games=len(events), report=grade(events, forward=True))


def save(name, result):
    temp = ROOT / (name + ".tmp")
    temp.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
    temp.replace(ROOT / (name + ".json"))


def run():
    FOLDER.mkdir(parents=True, exist_ok=True)
    codes = {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    count = Counter()
    while time.time() < UNTIL.timestamp():
        begin = time.time()
        batches_now = []
        try:
            with closing(read_db()) as db, closing(Decisions(trial)) as store:
                events = schedule(db)
                batches_now = list(batches(events, codes, store, trial, begin))
            for spec in batches_now:
                count[snapshot(spec, FOLDER)] += 1
        except Exception:
            traceback.print_exc()
            count["error"] += 1
        save(
            "status",
            dict(
                at=time.time(),
                pid=os.getpid(),
                trial=trial,
                batches=len(batches_now),
                counts=count,
                until=UNTIL.timestamp(),
            ),
        )
        time.sleep(max(0, min(UNTIL.timestamp(), (int(begin // 30) + 1) * 30 + 0.25) - time.time()))
    save("forward", replay(FOLDER))


if __name__ == "__main__":
    run()
