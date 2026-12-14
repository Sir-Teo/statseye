"""Read genuine paired books, size-screened price snapshots and finalized payouts."""

import gzip
import hashlib
import json
import os
import time
from collections import Counter, defaultdict
from datetime import timedelta
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import ROOT as EDGE
from research.edge.execution import fee, intents
from research.execution import live as depth
from research.rotation.grade import delayed, tape
from research.rotation.pilot import slate
from statseye.core import instant, stamp
from statseye.exchange import BASE

from .archive import HERE, ROOT
from .ledger import choose, names

FOLDER = ROOT / "depth15"


def batches(event, record, lead, delay):
    deadline, key, lines = record
    for spec in depth.chunks(event, deadline, key, lines, delay):
        if lead == 15:
            spec.update(plan=checksum(HERE / "pilot.md"), lead=lead)
        yield spec


def settlements(lines):
    """Use existing finalized captures first. Cache any missing series separately."""
    paid = {}
    errors = {}
    folder = ROOT / "settlements"
    folder.mkdir(exist_ok=True)
    for tag in sorted({v["key"].rsplit("-", 2)[0] for v in lines}):
        try:
            url = BASE + "?" + urlencode(dict(event_ticker=tag, limit=1000))
            filename = hashlib.sha256(url.encode()).hexdigest() + ".gz"
            path = folder / filename
            shared = EDGE / "settlements" / filename
            if path.exists():
                raw = gzip.decompress(path.read_bytes())
            elif shared.exists():
                raw = gzip.decompress(shared.read_bytes())
            else:
                require(os.getenv("STATSEYE_OFFLINE") != "1", "settlement unavailable")
                time.sleep(0.35)
                with urlopen(url, timeout=4) as f:
                    raw = f.read(16 << 20)
            body = json.loads(raw)
            require(not body["cursor"], "pagination")
            values = {}
            for m in body["markets"]:
                require(m["event_ticker"] == tag and m["ticker"] not in values, "wrong series")
                if m["status"] == "finalized" and m.get("settlement_value_dollars") is not None:
                    value = float(m["settlement_value_dollars"])
                    require(0 <= value <= 1, "invalid settlement")
                    values[m["ticker"]] = value
            paid.update(values)
            if not path.exists() and all(
                v["key"] in values for v in lines if v["key"].rsplit("-", 2)[0] == tag
            ):
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(gzip.compress(raw, mtime=0))
                tmp.replace(path)
        except Exception as exc:
            errors[tag] = str(exc)[:160]
    return paid, errors


def price_result(lines, prices, paid, key, unit):
    asks = np.array([v["asks"] for v in lines])
    p = np.array([v[key] for v in lines])
    active, side, _ = intents(p, asks, np.ones(len(p), bool), unit=unit)
    counts = Counter()
    net = 0.0
    for i in np.flatnonzero(active):
        name = lines[i]["key"]
        value = prices[i, side[i]]
        if not 0 < value < 1:
            counts["missing"] += 1
            continue
        if value > asks[i, side[i]] + 1e-9:
            counts["worse"] += 1
            continue
        counts["matched"] += 1
        if name not in paid:
            counts["pending"] += 1
            continue
        y = paid[name]
        require(0 <= y <= 1, "invalid payout")
        net += (1 - y if side[i] else y) - value - fee(value, unit=unit)
    return dict(
        signals=int(active.sum()),
        matched=counts["matched"],
        missing=counts["missing"],
        worse=counts["worse"],
        pending=counts["pending"],
        net=None if counts["pending"] else float(net),
    )


def depth_result(lines, books, paid, name, unit):
    result = depth.simulate(lines, books, paid, name, unit)
    if not lines:
        return result
    p = np.array([v[name] for v in lines])
    asks = np.array([v["asks"] for v in lines])
    active, side, _ = intents(p, asks, np.ones(len(lines), bool), unit=unit)
    count = Counter()
    for i in np.flatnonzero(active):
        book = books.get(lines[i]["key"])
        if book is None:
            continue
        levels = book[side[i]]
        if not levels:
            count["empty"] += 1
        elif levels[0][0] > asks[i, side[i]] + 1e-9:
            count["worse"] += 1
    require(result.pop("outside_or_empty", 0) == sum(count.values()), "depth attribution drift")
    result.update(empty=count["empty"], worse=count["worse"])
    require(
        sum(result.get(k, 0) for k in ("empty", "worse", "partial", "missing", "matched"))
        == result["signals"],
        "unexplained signal",
    )
    return result


def depth_results(records, lines, paid, lead):
    out = {}
    for delay in depth.DELAYS:
        books = {}
        count = Counter()
        lags = []
        for event, record in records.items():
            for spec in batches(event, record, lead, delay):
                status, b, lag = depth.read(spec, depth.FOLDER if lead == 30 else FOLDER)
                count[status] += 1
                if status == "observed":
                    count["missing_keys"] += len(spec["keys"]) - len(b)
                    count["invalid_books"] += sum(v is None for v in b.values())
                    books.update(b)
                    lags.append(lag)
        out[str(delay)] = dict(
            requests=dict(count),
            books=len(books),
            median_lag=float(np.median(lags)) if lags else None,
            models={
                f"{k}/{u}": depth_result(lines, books, paid, k, u)
                for k in names(lead)
                for u in (100, 10000)
            },
        )
    return out


def performance(lines, lead):
    result = dict(n=len(lines))
    if lines:
        y = np.array([v["y"] for v in lines])
        result["brier"] = {
            k: float(np.mean((np.array([v[k] for v in lines]) - y) ** 2))
            for k in ("mid", *names(lead))
        }
    return result


def evaluate(games, labels, db, src, feed, w4, dest, lead, at, settle=settlements):
    groups = defaultdict(list)
    records = {}
    errors = {}
    scored = []
    prices = []
    lines = []
    mature = []
    for event, s in sorted(games.items()):
        if not event.startswith("002") or not slate(s):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=lead)
        if deadline > at:
            groups["upcoming"].append(event)
            continue
        try:
            status, chosen = choose(src, feed, w4, dest, s, lead)
            if not chosen:
                groups[status].append(event)
                continue
            if at <= deadline + timedelta(seconds=390):
                groups["collecting"].append(event)
                continue
            batch = chosen[2]
            future = delayed(batch, tape(db, event, deadline, at), deadline)
            label = labels.get(event)
            verified = (
                label is not None and max(label.available_at, tip + timedelta(hours=12)) <= at
            )
            active = []
            if verified:
                require(label.effective_at == tip and label.available_at > tip, "result timing")
                for v in batch:
                    player = label.data["players"].get(v["pid"])
                    if player and player["min"] > 0:
                        require(player["team_id"] == v["team"], "team drift")
                        active.append(dict(v, y=int(player[v["stat"]] >= v["threshold"])))
                mature.extend(batch)
                scored.extend(active)
            groups["graded" if verified else "pending"].append(event)
            records[event] = chosen
            lines.extend(batch)
            prices.extend(future)
        except Exception as exc:
            groups["invalid"].append(event)
            errors[event] = str(exc)[:200]
    require(len(lines) == len({v["key"] for v in lines}), "duplicated line")
    paid, unavailable = settle(mature) if mature else ({}, {})
    out = dict(
        at=stamp(at),
        model=dest.trial,
        lead=lead,
        games=len(records),
        coverage=dict(groups),
        errors=errors,
        tight=len(lines),
        mature=len(mature),
        no_minutes=len(mature) - len(scored),
        settled=sum(v["key"] in paid for v in mature),
        settlement_errors=unavailable,
        all_scores=performance(scored, lead),
        depth=depth_results(records, lines, paid, lead),
    )
    if lead == 15:
        out["confirmed_scores"] = performance([v for v in scored if v["updated"]], lead)
        out["confirmed_lines"] = sum(v["updated"] for v in lines)
    if lines:
        out["snapshots"] = {
            str(delay): {
                f"{k}/{u}": price_result(lines, np.array(prices)[:, j], paid, k, u)
                for k in names(lead)
                for u in (100, 10000)
            }
            for j, delay in enumerate((60, 180, 300))
        }
    return out
