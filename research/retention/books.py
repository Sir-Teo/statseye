"""Cutoff-safe inputs and first refresh targets from the local append-only feed."""

import json
from datetime import timedelta
from pathlib import Path

from research.arena.data import require
from research.price_trial.project import targets
from statseye.core import Fact, Scope, digest, instant, stamp
from statseye.exchange import EXCHANGE, SERIES

HERE = Path(__file__).parent
ROOT = Path(".data/retention")
SCOPE = Scope("basketball", "nba", "2027")
LEADS = (90, 75, 60, 45, 30, 15)
SEC = timedelta(seconds=1)


def histories(db, event, deadline, watermark):
    cutoff = deadline - 15 * SEC
    query = """SELECT subject, hash, body, available, revision FROM facts
      WHERE scope=? AND event=? AND source=? AND kind='player_book' AND basis='recorded'
      AND available BETWEEN ? AND ? AND batch<=? ORDER BY revision DESC"""
    books = {}
    for series, h, raw, available, revision in db._db.execute(
        query, (SCOPE.key, event, EXCHANGE, stamp(deadline - 420 * SEC), stamp(cutoff), watermark)
    ):
        require(digest(raw) == h, "bad book digest")
        f = Fact.from_dict(json.loads(raw))
        require(
            f.scope == SCOPE
            and f.event_id == event
            and f.subject == series
            and series in SERIES
            and f.kind == "player_book"
            and f.basis == "recorded"
            and f.source == EXCHANGE
            and stamp(f.available_at) == available
            and f.revision == revision
            and f.available_at <= cutoff,
            "receipt identity",
        )
        if not f.withdrawn:
            require(
                f.published_at is not None
                and f.published_at <= f.available_at
                and f.data["stat"] == SERIES[series],
                "series mismatch",
            )
        books.setdefault(series, []).append((h, f))
    return books


def valid(f, at):
    return (
        not f.withdrawn
        and f.published_at >= at - 120 * SEC
        and f.available_at <= at < instant(f.data["expires_at"])
    )


def lines(books, deadline):
    out = []
    for series, rows in sorted(books.items()):
        _, f = rows[0]
        if not valid(f, deadline):
            continue
        for key, (player, line, yes, no) in sorted(f.data["quotes"].items()):
            if abs(yes + no - 1.01) > 1e-9:
                continue
            require(
                key.startswith(series + "-") and 0 < yes < 1 and 0 < no < 1 and line % 1 == 0.5,
                "invalid offer",
            )
            previous = []
            for _, past in rows[1:]:
                if past.withdrawn:
                    break
                if past.published_at < deadline - 315 * SEC or past.published_at >= f.published_at:
                    continue
                value = past.data["quotes"].get(key)
                if value:
                    require(value[:2] == [player, line], "changed contract")
                    previous.append(value[2:])
            moved = any(abs(y - yes) > 1e-9 or abs(n - no) > 1e-9 for y, n in previous)
            out.append(
                dict(
                    key=key,
                    player=player,
                    strike=int(line + 0.5),
                    stat=SERIES[series],
                    ask=[yes, no],
                    age=(deadline - f.published_at).total_seconds(),
                    prior=len(previous),
                    moved=moved,
                )
            )
    return out


def snapshot(db, event, deadline, watermark):
    books = histories(db, event, deadline, watermark)
    return dict(
        hashes={k: [h for h, _ in v] for k, v in books.items()}, lines=lines(books, deadline)
    )


def observe(db, event, deadline, questions, at, watermark):
    target = deadline + 300 * SEC
    end = target + 90 * SEC
    require(at >= end, "incomplete target window")
    sql = """SELECT subject,hash,body,available,revision FROM facts WHERE scope=? AND event=?
      AND source=? AND kind='player_book' AND basis='recorded' AND batch<=?
      AND available BETWEEN ? AND ? ORDER BY available, revision DESC"""
    books = {}
    for k, h, raw, available, revision in db._db.execute(
        sql, (SCOPE.key, event, EXCHANGE, watermark, stamp(target), stamp(end))
    ):
        if k in books:
            continue
        require(digest(raw) == h, "target digest")
        f = Fact.from_dict(json.loads(raw))
        require(
            f.scope == SCOPE
            and f.event_id == event
            and f.subject == k
            and k in SERIES
            and f.kind == "player_book"
            and f.basis == "recorded"
            and f.source == EXCHANGE
            and stamp(f.available_at) == available
            and f.revision == revision,
            "target identity",
        )
        if f.published_at is None or f.published_at < target:
            continue
        require(f.published_at <= f.available_at <= end, "target clock")
        ok = not f.withdrawn and f.available_at < instant(f.data["expires_at"])
        require(not ok or f.data["stat"] == SERIES[k], "stat drift")
        info = dict(
            hash=h,
            published=stamp(f.published_at),
            available=available,
            revision=revision,
            valid=ok,
        )
        books[k] = (info, f.data["quotes"] if ok else {})
    outcome = targets(questions, books)
    for row in outcome:
        key = row["key"]
        if row["status"] == "observed":
            row["ask"] = books[key.split("-")[0]][1][key][2:]
        else:
            row["ask"] = None
    return dict(books={k: v[0] for k, v in books.items()}, outcomes=outcome)
