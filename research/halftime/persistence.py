"""W402–403. Verify the first fresh offers after actual issue, using local receipts only."""

import gzip
import hashlib
import json
import time
from collections import Counter
from contextlib import ExitStack
from email.utils import parsedate_to_datetime

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee, intents
from research.intermission import receipts

from .forecast import prices
from .inputs import Mark, verify_game
from .pilot import HERE, Worker

PLAN = "a8379450f79447fd05e9681955050b3ef8e72a1e7309e28eecc5bf820bb0068f"
DELAYS = (0, 15, 30, 60, 180, 300)


def select(row):
    lines = [r for r in row["lines"] if r["width"] <= 0.010000001]
    if not lines:
        return []
    take, side, edge = intents(
        np.array([r["quarter"] for r in lines]),
        np.array([r["asks"] for r in lines]),
        np.ones(len(lines), bool),
    )
    chosen = {}
    for i in sorted(np.flatnonzero(take), key=lambda j: (-edge[j], lines[j]["key"])):
        r = lines[i]
        chosen.setdefault(
            r["pid"],
            dict(
                key=r["key"],
                pid=r["pid"],
                strike=r["strike"],
                side=int(side[i]),
                edge=float(edge[i]),
                asks=r["asks"],
            ),
        )
    return list(chosen.values())


def stream(db, game):
    out = {False: [], True: []}
    last = 0
    query = """SELECT id,source,url,start,received,server,sha,body,error FROM receipts
        WHERE source=? OR url=? ORDER BY id"""
    for seq, key, url, start, at, server, sha, blob, error in db.execute(
        query, (game["espn"], receipts.url(game))
    ):
        book = key == "prices"
        require(
            url
            == (
                receipts.url(game)
                if book
                else receipts.source.ESPN + "summary?event=" + game["espn"]
            ),
            "wrong response",
        )
        raw = gzip.decompress(blob)
        require(
            hashlib.sha256(raw).hexdigest() == sha
            and at >= max(last, start)
            and receipts.active(game, start),
            "receipt drift",
        )
        last = at
        out[book].append(Mark(seq, start, at, server, sha, None if error else json.loads(raw)))
    return out[False], out[True]


def first_after(marks, t):
    return min((m for m in marks if m.start > t), key=lambda m: (m.start, m.seq), default=None)


def check(row, game, mapping, plays, books, signals, delay, now):
    due = row["finished"] + delay
    report = dict(due=due, n=len(signals))

    def stop(reason):
        return dict(report, state=reason)

    if now < due + 90:
        return stop("pending")
    price = first_after(books, due)
    if price is None or price.at >= due + 45:
        return stop("missing price")
    report["price"] = price.pin()
    if not price.fresh_price(due + 45) or parsedate_to_datetime(price.server).timestamp() <= due:
        return stop("failed or stale price")
    play = first_after(plays, price.at)
    if play is None or play.at >= price.at + 45:
        return stop("missing confirmation")
    report["play"] = play.pin()
    if not play.body:
        return stop("failed confirmation")
    original = next((m for m in plays if m.seq == row["pins"]["first"]["seq"]), None)
    require(original is not None and original.pin() == row["pins"]["first"], "lost marker")
    try:
        for m in plays:
            if row["cut"] <= m.at <= play.at and m.body:
                verify_game(m.body, game)
                if receipts.resume(m.body):
                    return stop("resumed")
        end = receipts.prefix(play.body)
        marker = receipts.prefix(original.body)[-1].get("id")
        if not end or not marker or end[-1].get("id") != marker:
            return stop("changed period end")
        later, skips = prices(price, price.at + 1e-6, game, mapping, row["people"])
    except (TypeError, KeyError, ValueError, IndexError):
        return stop("invalid response")
    by_key = {v["key"]: v for v in later}
    report.update(skipped=skips, lines=[])
    for signal in signals:
        k = signal["key"]
        v = by_key.get(k)
        if not v or (v["pid"], v["strike"]) != (signal["pid"], signal["strike"]):
            report["lines"].append(dict(key=k, state="missing"))
            continue
        before = np.array(signal["asks"])
        after = np.array(v["asks"])
        j = signal["side"]
        ok = after <= before + 1e-9
        delta = after + fee(after) - before - fee(before)
        report["lines"].append(
            dict(
                key=k,
                state="visible" if ok[j] else "worse",
                opposite_visible=bool(ok[1 - j]),
                cost_change=float(delta[j]),
                asks=v["asks"],
            )
        )
    return stop("checked")


def audit(worker, now):
    report = dict(trial=worker.trial, head=worker.head, plan=PLAN, at=now, games={})
    counts = {str(h): Counter() for h in DELAYS}
    for event, row in worker.rows.items():
        game = worker.sources.rows[row["espn"]]
        plays, books = stream(worker.receipts, game)
        signals = select(row)
        out = dict(signals=signals, delays={}, cut=row["cut"], finished=row["finished"])
        for h in DELAYS:
            result = check(row, game, worker.sources.mapping, plays, books, signals, h, now)
            out["delays"][str(h)] = result
            aggregate = counts[str(h)]
            aggregate["selected"] += len(signals)
            if result["state"] == "checked":
                for v in result["lines"]:
                    aggregate[v["state"]] += 1
                    aggregate["opposite_visible"] += int(v.get("opposite_visible", False))
            else:
                aggregate[result["state"]] += len(signals)
        report["games"][event] = out
    report["counts"] = counts
    return report


if __name__ == "__main__":
    require(checksum(HERE / "persistence.md") == PLAN, "protocol drift")
    with ExitStack() as stack:
        reader = Worker(stack, False)
        reader.receipts.execute("BEGIN")
        print(json.dumps(audit(reader, time.time()), indent=2, allow_nan=False))
