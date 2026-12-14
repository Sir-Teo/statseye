"""Cross-source comparisons on identical events, sides and thresholds."""

import gzip
import hashlib
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import require
from statseye.nba_feeds import Catalog

from .capture import RAW, ROOT, endpoints, epoch, read_db, schedule
from .news import announcements, home_prices, reaction, starters


def latest(tape, at):
    i = bisect_right(tape, at, key=lambda v: v[0]) - 1
    if i >= 0:
        ready, published, expiry, p = tape[i]
        if at < expiry and 0 <= at - published <= 120 and published <= ready:
            return p
    return None


def lead(rows):
    # Change the anchor by half the disagreement, once in each direction.
    if not rows:
        return dict(n=0)
    e, x, y, u, v = zip(*rows, strict=True)
    x, y, u, v = map(np.asarray, (x, y, u, v))

    def mse(z):
        return float(np.mean(z * z))

    return dict(
        n=len(rows),
        games=len(set(e)),
        mean_gap=float(abs(x - y).mean()),
        exchange_static=mse(x - u),
        exchange_blend=mse((x + y) / 2 - u),
        other_static=mse(y - v),
        other_blend=mse((x + y) / 2 - v),
    )


def money(db, books, events):
    tape = defaultdict(list)
    for e, t, b in db.execute(
        "select event,available,body from facts where subject='espn.100.moneyline' and kind='price_quote' order by available"
    ):
        f = json.loads(b)
        r = f["value"]
        if f["withdrawn"]:
            tape[e].append((epoch(t), epoch(t), epoch(t), None))
            continue
        a, h = r["odds"]["away"], r["odds"]["home"]
        tape[e].append((epoch(t), epoch(f["published_at"]), epoch(r["expires_at"]), a / (a + h)))
    pairs = []
    for e, (tip, bars) in books.items():
        if e not in tape:
            continue
        require(epoch(events[e]["starts_at"]) == tip, "tip mismatch")

        def pair(i, bars=bars, e=e, tip=tip):
            b = bars.get(str(i))
            if b is None or b[1] - b[0] > 0.05 + 1e-9:
                return None
            other = latest(tape[e], tip + i * 60)
            if other is not None:
                return ((b[1] + b[0]) / 2, other)

        for i in range(-120, -5, 5):
            current, future = pair(i), pair(i + 5)
            if current and future:
                pairs.append([e, *current, *future])
    return lead(pairs), tape


def parse_props(data, slug, tip, catalog):
    types = {
        "points": ("pts", "Points"),
        "rebounds": ("reb", "Rebounds"),
        "assists": ("ast", "Assists"),
        "threes": ("fg3m", "3-Pointers Made"),
    }
    if len(data) != 1 or data[0].get("slug") != slug:
        return {}
    prices = {}
    for m in data[0]["markets"]:
        typ = m.get("sportsMarketType")
        if typ not in types or not m["active"] or m["closed"] or not m.get("acceptingOrders"):
            continue
        if epoch(m["gameStartTime"]) != tip or not m.get("bestBid") or not m.get("bestAsk"):
            continue
        stat, label = types[typ]
        match = re.fullmatch(r"(.+): " + label + r" O/U ([0-9]+\.5)", m["question"])
        if not match or json.loads(m["outcomes"]) != ["Yes", "No"] or float(match[2]) != m["line"]:
            continue
        if (
            'will resolve to "Yes" if' not in m["description"]
            or "more than " + match[2] not in m["description"]
        ):
            continue
        p = catalog.player(match[1])
        if p is None:
            continue
        b, a = m["bestBid"], m["bestAsk"]
        if not 0 < b <= a < 1:
            continue
        key = p, stat, m["line"]
        require(key not in prices, "ambiguous Gamma threshold")
        prices[key] = (epoch(m["updatedAt"]), (a + b) / 2, a - b)
    return prices


def recorded(db, watermark=2**63 - 1):
    return [
        (e, epoch(t), json.loads(b))
        for e, t, b in db.execute(
            "select event,available,body from facts where kind='player_book' and batch<=? order by available",
            (watermark,),
        )
    ]


def supplements(events, tape, rows):
    catalog = Catalog(Path(".data/nba"), 2027)
    codes = {v: k for k, v in catalog.teams.items()}
    local = defaultdict(list)
    for e, t, f in rows:
        r = f["value"]
        local[e, r["stat"]].append(
            (t, epoch(f["published_at"]), epoch(r["expires_at"]), r["quotes"])
        )
    counts = Counter()
    fees = {}
    matched = set()
    fresh = set()
    usable = set()
    winners = []
    history = defaultdict(list)
    for line in (ROOT / "requests.jsonl").read_text().splitlines(keepends=True):
        if not line.endswith("\n"):
            continue
        log = json.loads(line)
        if "sha" not in log:
            counts["failed"] += 1
            continue
        raw = gzip.decompress((RAW / (log["sha"] + ".gz")).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == log["sha"], "supplement hash")
        data = json.loads(raw)
        e, k, t, source = map(log.get, ("event", "kind", "received", "source"))
        if k == "fee":
            r = data["series"]
            require(r["ticker"] == e, "fee identity")
            fees[e] = [r["fee_type"], r["fee_multiplier"]]
            continue
        s = events[e]
        tip = epoch(s["starts_at"])
        require(log["url"] == endpoints(s, codes)[k], "event identity")
        if t >= tip:
            continue
        counts[k] += 1
        if k == "winner":
            ticker = log["url"].split("=")[-1] + "-" + codes[s["participants"][0]]
            for r in data["markets"]:
                if r["ticker"] != ticker or r["status"] != "active" or not 0 <= t - source <= 120:
                    continue
                b, a = float(r["yes_bid_dollars"]), float(r["yes_ask_dollars"])
                other = latest(tape[e], t)
                if other is not None and 0 < b <= a < 1 and a - b <= 0.05 + 1e-10:
                    winners.append(abs((a + b) / 2 - other))
            continue
        prices = parse_props(data, log["url"].split("=")[-1], tip, catalog)
        for stat in ("pts", "ast", "reb", "fg3m"):
            books = latest(local[e, stat], t) or {}
            for ticker, (pid, x, a, no) in books.items():
                v = prices.get((pid, stat, x))
                if v is None:
                    continue
                matched.add(ticker)
                updated, y, w = v
                if not (0 <= t - source <= 120 and 0 <= t - updated <= 120):
                    continue
                fresh.add(ticker)
                if w > 0.05 + 1e-9 or a + no > 1.05 + 1e-9:
                    continue
                usable.add(ticker)
                history[e, ticker].append((t, (a + 1 - no) / 2, y))
    pairs = []
    for (e, _), series in history.items():
        for t, x, y in series:
            nxt = next(((u, v) for ts, u, v in series if 300 <= ts - t < 375), None)
            if nxt:
                pairs.append((e, x, y, *nxt))
    return dict(
        fees=fees,
        requests=counts,
        exact=len(matched),
        fresh=len(fresh),
        within_five_cents=len(usable),
        lead=lead(pairs),
        winner_pairs=len(winners),
        winner_mean_gap=float(np.mean(winners)) if winners else None,
    )


def run():
    books = home_prices()
    with closing(read_db()) as db:
        db.execute("BEGIN")
        events = schedule(db)
        live = announcements(db)
        lineups = list(starters(db))
        winner, tape = money(db, books, events)
        rows = recorded(db)
    return dict(
        espn=winner,
        live=supplements(events, tape, rows),
        revisions=len(live),
        confirmations=len(lineups),
        news=reaction([(e, t) for e, t, *_ in live], books),
        starters=reaction([(e, t) for e, t, *_ in lineups], books),
    )


if __name__ == "__main__":
    result = run()
    (ROOT / "venues.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(result)
