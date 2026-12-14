"""Read-only snapshots of public NBA player thresholds on Kalshi."""

import re
from collections import Counter, defaultdict
from datetime import timedelta
from math import isfinite
from statistics import fmean
from urllib.parse import urlencode

from .core import instant, parse_json, stamp
from .nba_feeds import ET
from .predict import distribution, tails
from .prospective import Update

EXCHANGE = "kalshi-nba-v1"
SERIES = {
    "KXNBAPTS": "pts",
    "KXNBAREB": "reb",
    "KXNBAAST": "ast",
    "KXNBA3PT": "fg3m",
    "KXNBAPRA": "pra",
}
BASE = "https://external-api.kalshi.com/trade-api/v2/markets"


def url(series, cursor=""):
    args = dict(series_ticker=series, status="open", limit=1000)
    if cursor:
        args["cursor"] = cursor
    return BASE + "?" + urlencode(args)


def retrieve(series, request):
    """Read all pages. A partial collection never replaces a complete snapshot."""
    cursor = ""
    pages = []
    seen = set()
    for _ in range(8):
        endpoint = url(series, cursor)
        raw, at, received = request(endpoint)
        data = parse_json(raw.decode())
        if not isinstance(data["markets"], list):
            raise ValueError("malformed markets")
        pages.append((endpoint, raw, at, data["markets"], received))
        cursor = data["cursor"]
        if cursor == "":
            return pages
        if not isinstance(cursor, str) or cursor in seen:
            raise ValueError("invalid market cursor")
        seen.add(cursor)
    raise ValueError("market pagination limit")


def snapshots(series, pages, catalog, games, received):
    codes = {v: k for k, v in catalog.teams.items()}
    events = {}
    for event, s in games.items():
        home, away = map(codes.get, s["participants"])
        day = instant(s["starts_at"]).astimezone(ET)
        tag = f"{series}-{day:%y%b%d}{away}{home}".upper()
        if tag in events:
            raise ValueError("ambiguous exchange event")
        events[tag] = event
    oldest = min(p[2] for p in pages)
    latest = max(p[2] for p in pages)
    if latest > received or received - oldest > timedelta(seconds=90):
        raise ValueError("stale or future market response")
    books = defaultdict(dict)
    rejected = Counter()
    unknown = set()
    seen = set()
    for _, _, at, rows, observed in pages:
        if at > observed:
            raise ValueError("future response time")
        for r in rows:
            tag = r["event_ticker"]
            if tag not in events:
                continue
            event = events[tag]
            key = r["ticker"]
            if key in seen:
                raise ValueError("duplicate market across pages")
            seen.add(key)
            m = re.fullmatch(r"(.+): ([1-9][0-9]*)\+", r["yes_sub_title"])
            if (
                not m
                or r["market_type"] != "binary"
                or r["strike_type"] != "greater"
                or r["floor_strike"] != int(m[2]) - 0.5
                or not key.startswith(tag + "-")
                or not key.endswith("-" + m[2])
                or key[len(tag) + 1 : len(tag) + 4] not in (tag[-6:-3], tag[-3:])
            ):
                rejected["contract"] += 1
                continue
            if (
                r["status"] != "active"
                or r.get("result")
                or instant(r["updated_time"]) > at
                or not instant(r["open_time"]) <= at < instant(r["close_time"])
            ):
                rejected["timing"] += 1
                continue
            pid = catalog.player(m[1])
            if not pid:
                unknown.add(m[1])
                rejected["identity"] += 1
                continue
            yes, no = float(r["yes_ask_dollars"]), float(r["no_ask_dollars"])
            sizes = [float(r[k]) for k in ("yes_bid_size_fp", "yes_ask_size_fp")]
            if (
                not 0 < yes < 1
                or not 0 < no < 1
                or yes + no < 1 - 1e-9
                or any(not isfinite(v) or v < 1 for v in sizes)
            ):
                rejected["incomplete"] += 1
                continue
            books[event][key] = [pid, r["floor_strike"], yes, no]
    updates = []
    for event, slot in games.items():
        end = min(instant(slot["starts_at"]), oldest + timedelta(seconds=210))
        if end <= received:
            continue
        value = dict(stat=SERIES[series], expires_at=stamp(end), quotes=books[event])
        updates.append(Update(event, "player_book", value, series, latest))
    return updates, dict(
        accepted=sum(len(x) for x in books.values()),
        skipped=dict(rejected),
        unresolved=sorted(unknown),
    )


def project(snap, control, players):
    """Compact parallel thresholds. Keep ticker, offered probabilities and exact model price."""
    result = {}
    for f in snap.facts:
        if f.source != EXCHANGE or f.kind != "player_book":
            continue
        book = f.data
        if instant(book["expires_at"]) <= snap.cutoff:
            continue
        stat = book["stat"]
        pmfs = {}
        rows = {}
        for key, (pid, line, yes, no) in book["quotes"].items():
            mean = players.get(pid, {}).get("stats", {}).get(stat)
            if mean is None:
                continue
            if pid not in pmfs:
                pmfs[pid] = distribution(control, stat, mean)
            rows[key] = [pid, line, yes, no, tails(pmfs[pid], line)["over"]]
        result[stat] = dict(
            expires_at=book["expires_at"],
            revision=f.revision,
            quotes=rows,
            unmatched=len(book["quotes"]) - len(rows),
        )
    return result


def central(rows):
    """One line per player chosen solely from the two observed prices."""
    best = {}
    for key, (pid, line, yes, no, _p) in rows.items():
        order = (abs(yes / (yes + no) - 0.5), yes + no, line, key)
        if pid not in best or order < best[pid][0]:
            best[pid] = (order, key)
    return {key for _, key in best.values()}


def comparison(cases):
    # Score both a single representative threshold and the correlated full ladder.
    metrics = defaultdict(lambda: defaultdict(list))
    skipped = Counter()
    games = defaultdict(set)
    for event, finished, books, actual in cases:
        for stat, book in books.items():
            skipped["no_model"] += book["unmatched"]
            if instant(book["expires_at"]) <= finished:
                skipped["expired"] += len(book["quotes"])
                continue
            main = central(book["quotes"])
            for key, (pid, line, yes, no, p) in book["quotes"].items():
                data = actual.get(pid, {})
                if not data.get("min") or stat not in data:
                    skipped["no_positive_minutes_or_stat"] += 1
                    continue
                y = data[stat] > line
                m = yes / (yes + no)
                games[stat].add(event)
                err = ((p - y) ** 2, (m - y) ** 2)
                metrics[stat]["all"].append(err)
                if key in main:
                    metrics[stat]["central"].append(err)

    def score(rows):
        return dict(
            n=len(rows),
            model_brier=fmean(p for p, q in rows),
            market_brier=fmean(q for p, q in rows),
        )

    return dict(
        skipped=dict(skipped),
        stats={
            k: dict(
                games=len(games[k]), **{category: score(rows) for category, rows in group.items()}
            )
            for k, group in metrics.items()
        },
    )
