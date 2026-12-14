"""Analyze fresh public observations without implying venue-level fills."""

import gzip
import hashlib
import json
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import require
from research.edge.capture import epoch, read_db, schedule
from statseye.nba_feeds import Catalog, american

from .depth import ROOT, levels, walk


def sportsbook(g, codes, ts, events):
    if g["status"] != "scheduled" or g["real_status"] != "scheduled":
        return []
    teams = {r["id"]: r["abbr"] for r in g["teams"]}
    ids = [g["home_team_id"], g["away_team_id"]]
    tip = epoch(g["start_time"])
    if tip <= ts:
        return []
    clubs = [teams[j] for j in ids]
    valid = [
        e
        for e, s in events.items()
        if epoch(s["starts_at"]) == tip and [codes[x] for x in s["participants"]] == clubs
    ]
    if len(valid) != 1:
        return []
    prices = []
    for book, markets in g.get("markets", {}).items():
        for name, sides in [
            ("moneyline", ("home", "away")),
            ("spread", ("home", "away")),
            ("total", ("over", "under")),
        ]:
            pair = markets.get("event", {}).get(name, [])
            if len(pair) != 2 or {r["side"] for r in pair} != set(sides):
                continue
            if any(
                r.get("is_live")
                or r.get("is_alt_market")
                or r.get("line_status", "normal") != "normal"
                or str(r.get("book_id")) != book
                or r.get("event_id") != g["id"]
                or r.get("period") != "event"
                or r.get("type") != name
                for r in pair
            ):
                continue
            a, b = sorted(pair, key=lambda x: sides.index(x["side"]))
            if a.get("market_id") != b.get("market_id") or not a.get("market_id"):
                continue
            if name != "total" and [a.get("team_id"), b.get("team_id")] != ids:
                continue
            if a["value"] != (-b["value"] if name == "spread" else b["value"]):
                continue
            if not all(isinstance(r.get("odds"), int) and abs(r["odds"]) >= 100 for r in pair):
                continue
            p, q = [1 / american(r["odds"]) for r in (a, b)]
            prices.append(
                dict(
                    event=valid[0],
                    book=book,
                    market=name,
                    line=a["value"],
                    p=p / (p + q),
                    odds=[a["odds"], b["odds"]],
                )
            )
    return prices


def load():
    codes = {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}
    with closing(read_db()) as db:
        events = schedule(db)
    tape = defaultdict(list)
    lines = []
    missing = Counter()
    with (ROOT / "tape.jsonl").open() as log:
        for line in log:
            if not line.endswith("\n"):
                continue
            row = json.loads(line)
            if row.get("error"):
                missing["requests"] += 1
                continue
            ts, src = row["received"], row["source"]
            require(0 <= ts - src <= 120 and row["start"] <= ts, "source timing")
            raw = gzip.decompress((ROOT / "raw" / (row["sha"] + ".gz")).read_bytes())
            require(hashlib.sha256(raw).hexdigest() == row["sha"], "raw digest")
            d = json.loads(raw)
            if row["kind"] == "books":
                for g in d["games"]:
                    lines.extend(
                        dict(p, received=ts, source=src) for p in sportsbook(g, codes, ts, events)
                    )
                continue
            e = row["event"]
            if ts >= row["tip"] or ts - src > 15 or epoch(events[e]["starts_at"]) != row["tip"]:
                missing["stale_or_late"] += 1
                continue
            keys = set(row["keys"])
            books = {}
            seen = set()
            for r in d["orderbooks"]:
                k = r["ticker"]
                require(k in keys and k not in seen, "unexpected or duplicate ticker")
                seen.add(k)
                try:
                    books[k] = levels(r["orderbook_fp"])
                except (KeyError, ValueError, TypeError):
                    missing["bad_depth"] += 1
            missing["missing_tickers"] += len(keys - seen)
            tape[e].append(dict(at=ts, source=src, keys=keys, books=books, tip=row["tip"]))
    return tape, lines, missing


def observation(tape, ticker, when, wait=45):
    # Never replace an empty first response with a later, favorable price.
    i = bisect_left(tape, when, key=lambda s: s["at"])
    for j in range(i, len(tape)):
        snap = tape[j]
        if snap["at"] > when + wait:
            break
        if ticker in snap["keys"] and when <= snap["source"] <= snap["at"] <= when + wait:
            return snap["at"], snap["books"].get(ticker)
    return None


def depth_stats(tape):
    sizes = (1, 10, 100)
    summary = Counter()
    unique = set()
    rows = defaultdict(list)
    for _e, snaps in tape.items():
        for start in snaps:
            for k, (yes, no) in start["books"].items():
                if k.startswith("KXNBAGAME-") or not yes or not no:
                    continue
                summary["two_sided"] += 1
                if yes[0][0] + no[0][0] > 1.01 + 1e-10:
                    continue
                unique.add(k)
                summary["tight"] += 1
                for side, book in enumerate([yes, no]):
                    limit = book[0][0]
                    for delay in (0, 60, 180, 300):
                        when = start["at"] + delay
                        if delay and snaps[-1]["at"] < when + 45:
                            continue
                        latest = observation(snaps, k, when) if delay else (when, (yes, no))
                        ladder = latest[1][side] if latest and latest[1] else []
                        for size in sizes:
                            filled = walk(ladder, size, limit)
                            crossed = walk(ladder, size)
                            rows[delay, size].append(
                                (
                                    bool(ladder),
                                    filled["full"],
                                    crossed["mean"] - limit if crossed["full"] else np.nan,
                                )
                            )
    stats = {}
    for (delay, size), values in rows.items():
        available, full, cost = np.array(values).T
        stats[f"{delay}s_{size}"] = dict(
            opportunities=len(values),
            observed=int(available.sum()),
            full_at_limit=int(full.sum()),
            fraction=float(full.mean()),
            crossable=int(np.isfinite(cost).sum()),
            mean_extra_if_cross=float(np.nanmean(cost)) if np.isfinite(cost).any() else None,
        )
    return dict(events=len(tape), unique_tight=len(unique), counts=summary, scenarios=stats)


def summarize():
    tape, lines, missing = load()
    stats = depth_stats(tape)
    stats["missing"] = missing
    stats["sportsbooks"] = dict(
        ids=sorted(set(r["book"] for r in lines)),
        pairs=Counter(r["market"] for r in lines),
        events=len({r["event"] for r in lines}),
    )
    (ROOT / "paired.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lines))
    (ROOT / "liquidity.json").write_text(json.dumps(stats, indent=2, allow_nan=False))
    return stats


if __name__ == "__main__":
    r = summarize()
    print(r["counts"], r["sportsbooks"], r["missing"])
    print(r["scenarios"].get("60s_1"))
