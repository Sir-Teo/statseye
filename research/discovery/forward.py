"""W427–429. Bind the frozen vectors to the actual parent journal and local clock."""

import gzip
import hashlib
import json
import time
from collections import Counter
from email.utils import parsedate_to_datetime

import numpy as np

from research.arena.data import require
from research.halftime.forecast import prices
from research.halftime.inputs import Mark, verify_game
from research.intermission import receipts
from statseye.core import canonical, digest

from .freeze import ARMS, HORIZONS, issue


def previous(db, game, at, through):
    # Fetch only records inside the original parent watermark. A failed request
    # counts as the last observation. Do not silently reach back through it.
    row = db.execute(
        """SELECT id,start,received,server,sha,body,error FROM receipts
        WHERE source='prices' AND url=? AND id<=? AND received<? ORDER BY id DESC LIMIT 1""",
        (receipts.url(game), through, at),
    ).fetchone()
    if not row:
        return None
    seq, start, received, server, sha, blob, error = row
    raw = gzip.decompress(blob)
    require(
        hashlib.sha256(raw).hexdigest() == sha
        and start <= received
        and receipts.active(game, start),
        "invalid price receipt",
    )
    return Mark(seq, start, received, server, sha, None if error else json.loads(raw))


def payload(entry, db, game, mapping, weights):
    row = entry.payload
    require(
        entry.kind == "halftime"
        and entry.key == row["event"] == game["event"]
        and row["espn"] == game["espn"]
        and row["tip"] == game["tip"]
        and row["cut"] <= row["finished"] <= row["cut"] + 15,
        "invalid parent",
    )
    past = {}
    pins = {}
    for h in (0, 1, 3):
        t = row["cut"] - h * 60
        mark = previous(db, game, t, row["through"])
        lines, _ = prices(mark, t, game, mapping, row["people"])
        pin = mark.pin() if mark else None
        if not h:
            require(
                pin == row["pins"]["price"] and canonical(lines) == canonical(row["lines"]),
                "different parent prices",
            )
        else:
            pins[str(h)] = pin
            past[h] = {v["key"]: v for v in lines}
    return dict(
        event=entry.key,
        parent=entry.head,
        cut=row["cut"],
        parent_finished=row["finished"],
        prior=pins,
        lines=issue(row["lines"], past, weights),
    )


def record(entry, db, game, mapping, weights, clock=time.time):
    start = clock()
    row = entry.payload
    if not row["finished"] <= start < row["cut"] + 20:
        return None
    result = payload(entry, db, game, mapping, weights)
    finish = clock()
    if not start <= finish < row["cut"] + 20:
        return None
    return dict(result, finished=finish)


def verify(data, entry, db, game, mapping, weights):
    baseline = payload(entry, db, game, mapping, weights)
    t = data["finished"]
    require(
        baseline["parent_finished"] <= t < baseline["cut"] + 20
        and canonical(data) == canonical(dict(baseline, finished=t)),
        "different issue",
    )


def endpoint(data, parent, game, mapping, plays, books, h, now):
    t = data["cut"] + h * 60
    if now < t:
        return dict(status="pending"), {}

    def last(seq):
        return next((x for x in reversed(seq) if x.at < t), None)

    play, book = last(plays), last(books)
    info = dict(at=t, play=play.pin() if play else None, price=book.pin() if book else None)

    def miss(reason):
        return dict(info, status=reason), {}

    if not play or not play.body or play.at < t - 45 or play.start <= data["finished"]:
        return miss("missing play")
    try:
        for mark in plays:
            if data["cut"] <= mark.at < t and mark.body:
                verify_game(mark.body, game)
                if receipts.resume(mark.body):
                    return miss("resumed")
        first = next((v for v in plays if v.seq == parent["pins"]["first"]["seq"]), None)
        require(
            first is not None and first.pin() == parent["pins"]["first"], "missing original marker"
        )
        orig = receipts.prefix(first.body)[-1].get("id")
        prefix = receipts.prefix(play.body)
        if not orig or not prefix or prefix[-1].get("id") != orig:
            return miss("marker changed")
        if (
            not book
            or not book.fresh_price(t)
            or min(book.start, parsedate_to_datetime(book.server).timestamp()) <= data["finished"]
        ):
            return miss("missing price")
        lines, skipped = prices(book, t, game, mapping, parent["people"])
    except (ValueError, TypeError, KeyError, IndexError):
        return miss("invalid snapshot")
    return dict(info, status="checked", skipped=skipped), {r["key"]: r for r in lines}


def outcomes(data, books, h):
    output = []
    for r in data["lines"]:
        q = books.get(r["key"])
        if q is None:
            code = "absent"
        elif (q["pid"], q["strike"]) != (r["pid"], r["strike"]):
            code = "different identity"
        elif q["width"] > 0.010000001:
            code = "wide"
        else:
            code = "paired"
        change = q["mid"] - r["mid"] if code == "paired" else 0.0
        output.append(
            dict(
                key=r["key"],
                state=code,
                observed=0.0 if abs(change) < 1e-12 else change,
                predictions=r["changes"][str(h)],
            )
        )
    return output


def summarize(rows):
    out = dict(n=len(rows), states=dict(Counter(r["state"] for r in rows)))
    if rows:
        y = np.array([r["observed"] for r in rows])
        out.update(moved=int(np.count_nonzero(y)), zero=dict(mse=float((y * y).mean())))
        for k in ARMS:
            p = np.array([r["predictions"][k] for r in rows])
            out[k] = dict(
                mse=float(((p - y) ** 2).mean()),
                correct=int((p * y > 0).sum()),
                wrong=int((p * y < 0).sum()),
                mean_size_cents=float(abs(p).mean() * 100),
            )
    return out


def grade(records, now):
    groups = {str(h): [] for h in HORIZONS}
    checks = {}
    for data, parent, game, mapping, plays, books in records:
        row = checks[data["event"]] = {}
        for h in HORIZONS:
            info, eligible = endpoint(data, parent, game, mapping, plays, books, h, now)
            row[str(h)] = info
            if info["status"] != "pending":
                obs = outcomes(data, eligible, h)
                groups[str(h)].extend(obs)
                info.update(
                    n=len(obs),
                    hash=digest(canonical(obs)),
                    states=dict(Counter(r["state"] for r in obs)),
                )
    summary = {
        k: dict(all=summarize(rows), paired=summarize([r for r in rows if r["state"] == "paired"]))
        for k, rows in groups.items()
    }
    return dict(at=now, checks=checks, summary=summary)
