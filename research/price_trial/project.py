"""Price projections and first-receipt labels. Prediction inputs exclude future books."""

import json
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.linked.movement import interact, price
from research.redistribution.grade import tight
from statseye.core import Fact, digest, instant, stamp
from statseye.exchange import EXCHANGE, SERIES

from .export import FILE, FREEZE, HERE, smooth, sources


def load():
    pin = json.loads(FILE.read_text())
    require(
        pin["sources"] == sources()
        and pin["freeze"] == FREEZE >= pin["latest"]
        and pin["n"] == 12772,
        "forecast input drift",
    )
    return pin


def identity(upstream):
    files = [
        HERE / name
        for name in ("pilot.md", "pilot.py", "project.py", "export.py", "export.json", "check.json")
    ]
    files.extend(
        HERE.parent / name
        for name in (
            "linked/movement.py",
            "universal/tails.py",
            "redistribution/grade.py",
            "race/store.py",
        )
    )
    return digest(json.dumps([upstream, *[checksum(f) for f in files]]))


def project(pin, early, item, deadline):
    chosen = []
    keys = set()
    cache = {}
    for v in early["lines"]:
        if not tight(v, deadline) or abs(v["width"] - 0.01) > 1e-8:
            continue
        pid = v["player"]
        stat = v["stat"]
        strike = v["threshold"]
        key = v["key"]
        require(
            key not in keys
            and SERIES[key.split("-")[0]] == stat
            and type(strike) is int
            and strike > 0
            and instant(v["published"]) <= instant(item["cutoff"]) <= deadline,
            "line identity",
        )
        keys.add(key)
        if (pid, stat) not in cache:
            raw = np.asarray(item["players"][pid]["mass"][stat], dtype=float)[None, :]
            probs = smooth(raw, pin["weights"][stat])[0]
            require((probs > 0).all() and abs(probs.sum() - 1) < 1e-9, "invalid smoothed mass")
            cache[pid, stat] = probs
        w24 = float(cache[pid, stat][strike:].sum())
        age = (deadline - instant(v["published"])).total_seconds() / 60
        chosen.append(
            dict(key=key, player=pid, stat=stat, strike=strike, initial=v["mid"], age=age, w24=w24)
        )
    if chosen:
        q = np.array([v["initial"] for v in chosen])
        stat = np.array([v["stat"] for v in chosen])
        age = np.array([v["age"] for v in chosen])
        gap = np.array([v["w24"] for v in chosen]) - q
        base = price(stat, q, age)
        x = dict(price=base, sports=np.column_stack((base, interact(stat, gap))))
        for k, v in x.items():
            pred = np.clip(q + np.clip(v @ np.asarray(pin["beta"][k]), -0.08, 0.08), 0, 1)
            require(np.isfinite(pred).all(), "invalid movement")
            for r, p in zip(chosen, pred, strict=True):
                r[k] = float(p)
    return chosen


def receipts(db, scope, event, target, at):
    end = target + timedelta(seconds=90)
    require(at >= end, "target pending")
    query = """SELECT subject,hash,body FROM facts WHERE scope=? AND event=? AND source=?
      AND kind='player_book' AND basis='recorded' AND available BETWEEN ? AND ?
      ORDER BY available, revision DESC"""
    result = {}
    for series, h, raw in db._db.execute(
        query, (scope.key, event, EXCHANGE, stamp(target), stamp(end))
    ):
        if series in result:
            continue
        require(digest(raw) == h, "receipt digest")
        f = Fact.from_dict(json.loads(raw))
        require(
            f.scope == scope
            and f.event_id == event
            and f.source == EXCHANGE
            and f.subject == series
            and f.kind == "player_book"
            and f.basis == "recorded"
            and target <= f.available_at <= end,
            "receipt identity",
        )
        if f.published_at is None or f.published_at < target:
            continue
        require(f.published_at <= f.available_at, "price clock")
        info = dict(
            hash=h,
            published=stamp(f.published_at),
            available=stamp(f.available_at),
            revision=f.revision,
        )
        if f.withdrawn or f.available_at >= instant(f.data["expires_at"]):
            result[series] = (dict(info, valid=False), {})
        else:
            require(f.data["stat"] == SERIES[series], "stat drift")
            result[series] = (dict(info, valid=True), f.data["quotes"])
    return result


def targets(lines, books):
    out = []
    for r in lines:
        series = r["key"].split("-")[0]
        book = books.get(series)
        value = None
        status = "absent_series"
        if book:
            info, quotes = book
            status = "absent_ticker" if info["valid"] else "expired_or_withdrawn"
            if r["key"] in quotes:
                pid, x, yes, no = quotes[r["key"]]
                require(
                    info["valid"]
                    and r["player"] == pid
                    and x + 0.5 == r["strike"]
                    and 0 < yes < 1
                    and 0 < no < 1
                    and yes + no >= 1 - 1e-9,
                    "target drift",
                )
                value = (1 + yes - no) / 2
                status = "observed"
        out.append(dict(key=r["key"], target=value, status=status))
    return out
