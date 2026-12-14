"""W95–96. Replay the frozen dependence fit on later trades and original receipts."""

import json
import os
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.flow.archive import matrix
from research.flow.features import mid, quotes, width
from research.joint.export import ARTIFACT, PIN
from statseye.core import canonical, digest, instant
from statseye.exchange import EXCHANGE

from .extend import eastern
from .grade import price, settle
from .later import data, schedule
from .source import HERE, ROOT, Cache, write
from .transfer import analyze, predict


def epoch(v):
    return instant(v).timestamp()


def ledger(games):
    records = defaultdict(list)
    hashes = []
    with closing(read_db()) as db:
        db.execute("BEGIN")
        for game in sorted(games.values(), key=lambda g: g["event"]):
            event = game["event"]
            for subject, available, key, body in db.execute(
                "SELECT subject,available,hash,body FROM facts WHERE source=? AND event=? AND kind='player_book' AND basis='recorded' ORDER BY available,batch,revision",
                (EXCHANGE, event),
            ):
                r = json.loads(body)
                require(
                    digest(body) == key
                    and r["event_id"] == event
                    and r["subject"] == subject
                    and r["scope"] == dict(sport="basketball", competition="nba", season="2027")
                    and epoch(r["published_at"])
                    <= epoch(r["received_at"])
                    <= epoch(r["ready_at"])
                    <= epoch(available),
                    "bad receipt",
                )
                hashes.append(key)
                records[event, subject].append((epoch(available), r))
    return records, dict(
        n=len(hashes), digest=digest(canonical(hashes)), games=len({k[0] for k in records})
    )


def item(spec, p, w):
    require(0 < p < 1 and -1e-10 <= w < 1, "invalid midpoint")
    return dict(
        pid=(spec["event"], spec["player"]),
        stat=spec["stat"],
        strike=spec["strike"],
        prob=float(p),
        width=float(w),
    )


def recorded(history, t, key, spec):
    group = history.get((spec["event"], key.split("-")[0]), [])
    j = bisect_right(group, t, key=lambda x: x[0]) - 1
    if j < 0:
        return None
    available, r = group[j]
    require(available <= t, "receipt after cutoff")
    if r["withdrawn"] or t - epoch(r["published_at"]) > 120 or spec["opened"] > t:
        return None
    book = r["value"]
    if epoch(book["expires_at"]) <= t or key not in book["quotes"]:
        return None
    pid, line, yes, no = book["quotes"][key]
    require(
        pid == spec["player"] and book["stat"] == spec["stat"] and line + 0.5 == spec["strike"],
        "line mismatch",
    )
    return item(spec, (1 + yes - no) * 0.5, yes + no - 1)


def books(spec, bars, records):
    arrays = []
    for t, k, m in bars:
        arrays.append(matrix(m, k, t, spec[k]["opened"], False)[59:64])
    values, ages = quotes(np.asarray(arrays)[:, None])
    out = {k: {} for k in ("current", "delayed", "receipt")}
    for i, (t, k, _) in enumerate(bars):
        if not spec[k]["player"]:
            continue
        for lag, mode in enumerate(("current", "delayed")):
            pair = values[i, 0, -1 - lag]
            if np.isfinite(pair).all():
                require(
                    ages[i, 0, -1 - lag] <= 2 and spec[k]["opened"] <= t - 60 * lag, "quote timing"
                )
                out[mode][t, k] = item(spec[k], mid(pair), width(pair))
        v = recorded(records, t, k, spec[k])
        if v is not None:
            out["receipt"][t, k] = v
    return out


def assess(rows, book, spec, density):
    meta = {k: (v["opened"], v["paid"]) for k, v in spec.items()}
    counts = Counter()
    scored = []
    for r in rows:
        t = r["cut"]
        if not all(spec[k]["player"] for k, _ in r["legs"]):
            counts["unmapped"] += 1
            continue
        if not all((t, k) in book for k, _ in r["legs"]):
            counts["missing_price"] += 1
            continue
        legs = [(book[t, k], side) for k, side in r["legs"]]
        q = price(legs, density)
        if q is None:
            counts["multiple_strikes"] += 1
            continue
        status = settle(r, meta)
        if status == "missing":
            counts["unsettled"] += 1
            continue
        extra = predict(legs, density)
        require(abs(extra["tree"] - q["tree"]) < 1e-12, "tree drift")
        counts["scored"] += 1
        scored.append(
            dict(
                q,
                **extra,
                trade=r["yes"],
                side=r["taker"],
                paid=r["paid"],
                id=r["id"],
                status=status,
                date=eastern(t),
            )
        )
    require(len(rows) == sum(counts.values()), "missing trades")
    return scored, dict(counts)


def describe(scored):
    repeat = [v for v in scored if v["repeat"]]
    return dict(
        all=analyze(scored),
        repeat=analyze(repeat),
        tight_repeat=analyze([v for v in repeat if v["tight"]]),
        binary_repeat=analyze([v for v in repeat if v["status"] == "binary"]),
        yes_buy=sum(v["side"] == "yes" for v in repeat),
    )


def match(stored, candles, books_by_mode):
    left = {v["id"]: v for v in stored}
    right = {v["id"]: v for v in candles}
    keys = sorted(left.keys() & right.keys())
    common = books_by_mode["current"].keys() & books_by_mode["receipt"].keys()
    gaps = np.array(
        [
            abs(books_by_mode["current"][k]["prob"] - books_by_mode["receipt"][k]["prob"])
            for k in sorted(common)
        ]
    )
    return dict(
        n=len(common),
        changed=int((gaps > 1e-9).sum()),
        leg_mae=float(gaps.mean()) if len(gaps) else None,
        receipt=describe([left[k] for k in keys]),
        current=describe([right[k] for k in keys]),
    )


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    pin = json.loads((HERE / "later.json").read_text())
    fetch = Cache()
    rows, spec, bars, _ = data(fetch)
    require(
        pin["raw"] == fetch.hashes
        and pin["protocol"] == checksum(HERE / "later.md")
        and all(checksum(ROOT.parent / "nba" / k) == v for k, v in pin["catalog"].items()),
        "later input drift",
    )
    ref = json.loads(PIN.read_text())
    require(
        checksum(ARTIFACT) == ref["artifact"] and min(r["cut"] for r in rows) > ref["latest"],
        "future dependence table",
    )
    with np.load(ARTIFACT) as f:
        density = dict(f)
    records, checks = ledger(schedule())
    b = books(spec, bars, records)
    detail = {}
    scores = {}
    for mode, book in b.items():
        scored, counts = assess(rows, book, spec, density)
        days = {
            day: describe([v for v in scored if v["date"] == day])
            for day in sorted({eastern(r["cut"]) for r in rows})
        }
        scores[mode] = scored
        detail[mode] = dict(coverage=counts, by_day=days, pooled=describe(scored))
        print(mode, counts, detail[mode]["pooled"]["repeat"], flush=True)
    path = ROOT / "receipts.json"
    write(path, scores)
    write(
        ROOT / "receipt.json",
        dict(
            file=checksum(path),
            input=checksum(HERE / "later.json"),
            w76=checksum(PIN),
            ledger=checks,
            detail=detail,
            matched=match(scores["receipt"], scores["current"], b),
        ),
    )


if __name__ == "__main__":
    run()
