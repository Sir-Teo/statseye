"""One-slate read-only depth measurements keyed to the original W4 decisions."""

import gzip
import hashlib
import json
import os
import time
import traceback
from collections import Counter
from contextlib import closing
from datetime import timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee, intents
from research.edge.live import Decisions, Reader, payouts
from research.next.depth import levels, walk
from research.race.evaluate import facts
from research.race.models import ROOT as RACE
from research.race.project import Engine
from research.rotation.grade import PilotReader
from research.rotation.pilot import UNTIL, load, match, slate, state
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import BASE
from statseye.prospective import now

from .bars import HERE, ROOT

FOLDER = ROOT / "dec14"
DELAYS = (15, 30, 60, 180, 300)
WINDOW = 20


def chunks(event, deadline, source, lines, seconds):
    require(seconds in DELAYS, "unknown horizon")
    keys = sorted(r["key"] for r in lines)
    require(len(keys) == len(set(keys)), "duplicate ticker")
    for i in range(0, len(keys), 75):
        yield dict(
            event=event,
            target=deadline.timestamp() + seconds,
            decision=source,
            delay=seconds,
            keys=keys[i : i + 75],
            plan=checksum(HERE / "pilot.md"),
        )


def fetch(spec, folder):
    """Reserve before GET. A failed request can never be retried at a better price."""
    key = digest(canonical(spec))
    if (folder / (key + ".attempt")).exists():
        return
    url = BASE + "/orderbooks?" + urlencode({"tickers": spec["keys"]}, doseq=True)
    if not spec["target"] <= time.time() <= spec["target"] + WINDOW:
        return
    with (folder / (key + ".attempt")).open("x") as stream:
        print(canonical(spec), file=stream)
    result = dict(spec=spec, start=time.time())
    try:
        require(spec["target"] <= result["start"] <= spec["target"] + WINDOW, "missed deadline")
        with urlopen(url, timeout=4) as response:
            raw = response.read(12 << 20)
            result.update(
                received=time.time(),
                source=parsedate_to_datetime(response.headers["Date"]).timestamp(),
            )
        sha = hashlib.sha256(raw).hexdigest()
        path = folder / (sha + ".gz")
        if not path.exists():
            temp = path.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(raw, compresslevel=2, mtime=0))
            temp.replace(path)
        result["sha"] = sha
        json.loads(raw)
    except Exception as exc:
        result["error"] = str(exc)[:200]
    with (folder / (key + ".json")).open("x") as stream:
        print(canonical(result), file=stream)


def read(spec, folder):
    key = digest(canonical(spec))
    path = folder / (key + ".json")
    if not path.exists():
        return "incomplete" if (folder / (key + ".attempt")).exists() else "missed", {}, None
    record = json.loads(path.read_text())
    require(
        record["spec"] == spec and json.loads((folder / (key + ".attempt")).read_text()) == spec,
        "request changed",
    )
    if "error" in record:
        return "failure", {}, None
    target = spec["target"]
    ts = record["received"]
    if not (
        target <= record["start"] <= ts <= target + WINDOW
        and target <= record["source"] <= ts
        and ts - record["source"] <= 15
    ):
        return "stale", {}, None
    raw = gzip.decompress((folder / (record["sha"] + ".gz")).read_bytes())
    require(hashlib.sha256(raw).hexdigest() == record["sha"], "depth hash mismatch")
    books = {}
    for entry in json.loads(raw)["orderbooks"]:
        ticker = entry["ticker"]
        require(ticker in spec["keys"] and ticker not in books, "unexpected or duplicate book")
        try:
            books[ticker] = levels(entry["orderbook_fp"])
        except (KeyError, ValueError, TypeError):
            books[ticker] = None
    return "observed", books, ts - target


def selected(games, src, dest, model, at):
    records = {}
    misses = Counter()
    for event, s in games.items():
        if not slate(s):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=30)
        if at < deadline:
            misses["upcoming"] += 1
            continue
        row = src.select(event, tip, deadline)
        if row is None or row["teams"] != s.data["participants"]:
            misses["missing_e1"] += 1
            continue
        item = dest.select(event, tip, deadline)
        lines = match(item, row, deadline, model, src.trial)
        if lines is None:
            misses["missing_w4"] += 1
            continue
        records[event] = (deadline, digest(canonical(item)), lines)
    return records, misses


def capture(records, at, folder):
    batch = []
    for event, (deadline, key, lines) in records.items():
        for delay in DELAYS:
            elapsed = (at - deadline).total_seconds() - delay
            if 0 <= elapsed <= WINDOW:
                batch.extend(chunks(event, deadline, key, lines, delay))
    for spec in sorted(batch, key=lambda v: v["target"]):
        fetch(spec, folder)


def simulate(lines, books, paid, name, unit):
    if not lines:
        return dict(signals=0, matched=0, net=0.0)
    p = np.array([r[name] for r in lines])
    asks = np.array([r["asks"] for r in lines])
    active, side, _ = intents(p, asks, np.ones(len(lines), bool), unit=unit)
    signals = Counter()
    value = 0.0
    for i in np.flatnonzero(active):
        signals["signals"] += 1
        key = lines[i]["key"]
        book = books.get(key)
        if book is None:
            signals["missing"] += 1
            continue
        ladder = book[side[i]]
        limit = asks[i, side[i]]
        fill = walk(ladder, 1, limit)
        if not fill["full"]:
            signals["partial" if fill["quantity"] > 0 else "outside_or_empty"] += 1
            continue
        signals["matched"] += 1
        for size in (10, 100):
            signals["visible_" + str(size)] += int(walk(ladder, size, limit)["full"])
        if key not in paid:
            signals["pending"] += 1
            continue
        payout = paid[key]
        require(0 <= payout <= 1, "invalid settlement")
        price = fill["mean"]
        value += (1 - payout if side[i] else payout) - price - fee(price, unit=unit)
    return dict(
        signals=int(active.sum()),
        matched=signals["matched"],
        net=None if signals["pending"] else float(value),
        **{k: v for k, v in signals.items() if k not in ("signals", "matched")},
    )


def evaluate(records, labels, at, folder, settle=payouts):
    lines = []
    keys = set()
    paid = {}
    settled_events = 0
    for event, (deadline, _, group) in records.items():
        # Wait for all measurement windows so denominators match across delays.
        if (at - deadline).total_seconds() <= max(DELAYS) + WINDOW:
            continue
        keys.add(event)
        lines.extend(group)
        if event in labels and deadline < labels[event].available_at <= at:
            settled_events += 1
            if group:
                paid.update(settle(group))
    require(len(lines) == len({r["key"] for r in lines}), "ticker repeated across games")
    results = dict(
        games=len(keys),
        eligible=len(lines),
        with_results=settled_events,
        settled=len(paid),
        scenarios={},
    )
    for seconds in DELAYS:
        books = {}
        counts = Counter()
        times = []
        for event in sorted(keys):
            deadline, source, group = records[event]
            for spec in chunks(event, deadline, source, group, seconds):
                outcome, depth, lag = read(spec, folder)
                counts[outcome] += 1
                if outcome == "observed":
                    times.append(lag)
                    counts["absent_tickers"] += len(spec["keys"]) - len(depth)
                    counts["invalid_books"] += sum(v is None for v in depth.values())
                    books.update(depth)
        results["scenarios"][str(seconds)] = dict(
            requests=counts,
            median_sampling_lag=float(np.median(times)) if times else None,
            methods={
                f"{name}/{unit}": simulate(lines, books, paid, name, unit)
                for name in ("sports", "corrected")
                for unit in (100, 10000)
            },
        )
    return results


def run():
    FOLDER.mkdir(exist_ok=True, parents=True)
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    _, model = load()
    engine = Engine()
    refresh = 0
    with Reader() as db, closing(Decisions(trial)) as src, closing(PilotReader(model)) as dest:
        while now() < UNTIL:
            at = now()
            pause = 60.0
            info = dict(at=stamp(at), model=model, trial=trial, pid=os.getpid(), until=stamp(UNTIL))
            try:
                games, labels = facts(db.view(engine.scope), at)
                hot = any(
                    1400 < (instant(s.data["starts_at"]) - at).total_seconds() < 2010
                    for s in games.values()
                    if slate(s)
                )
                pause = 1.0 if hot else 60.0
                records, misses = selected(games, src, dest, model, at)
                info.update(games=len(records), coverage=misses, active=hot)
                if hot:
                    capture(records, at, FOLDER)
                elif time.time() >= refresh:
                    refresh = time.time() + 300
                    summary = evaluate(records, labels, at, FOLDER)
                    state(ROOT / "grade.json", dict(info, **summary))
            except Exception as exc:
                info["error"] = str(exc)
                traceback.print_exc()
            state(ROOT / "status.json", info)
            time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    run()
