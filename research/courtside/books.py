"""Small, bounded public event snapshots. No account or order access."""

from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from research.arena.data import require
from research.edge.capture import endpoints
from research.frontier.gamebook import decode
from statseye.core import instant, parse_json, stamp
from statseye.exchange import BASE
from statseye.live import fetch
from statseye.nba_feeds import Catalog
from statseye.prospective import now

SERIES = ("KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL")
SEC = timedelta(seconds=1)


@lru_cache(maxsize=1)
def codes():
    return {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}


def tag_for(teams, tip):
    return endpoints(dict(participants=teams, starts_at=stamp(tip)), codes())["winner"].split("-")[
        -1
    ]


def capture(series, tag, deadline, request=fetch, clock=now):
    require(series in SERIES, "unknown quote family")
    start = clock()
    if not deadline - 75 * SEC <= start < deadline:
        return dict(error="outside_window")
    try:
        data, published = request(BASE + f"?event_ticker={series}-{tag}&limit=1000")
        received = clock()
        return dict(
            start=stamp(start),
            published=stamp(published),
            received=stamp(received),
            body=data.decode(),
        )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return dict(error=type(exc).__name__, start=stamp(start), received=stamp(clock()))


def decode_page(series, tag, page, deadline):
    start, published, received = [instant(page[k]) for k in ("start", "published", "received")]
    require(
        deadline - 75 * SEC <= start <= received <= deadline
        and deadline - 120 * SEC <= published <= received,
        "invalid snapshot time",
    )
    age = (deadline - published).total_seconds()
    obj = parse_json(page["body"])
    require(obj["cursor"] == "" and isinstance(obj["markets"], list), "partial snapshot")
    seen = set()
    out = []
    event = series + "-" + tag
    for r in obj["markets"]:
        key = r["ticker"]
        require(
            r["event_ticker"] == event
            and key not in seen
            and key.startswith(event + "-")
            and r["market_type"] == "binary",
            "wrong contract",
        )
        seen.add(key)
        if series == SERIES[0] and key == event + "-" + tag[-6:-3]:
            continue
        spec = decode(r, series, tag)
        require(spec is not None and (spec[0] == "winner" or spec[1] > 0), "unexpected strike")
        if r["status"] != "active" or not instant(
            r["open_time"]
        ) <= published <= deadline < instant(r["close_time"]):
            continue
        bid = float(r["yes_bid_dollars"])
        ask = float(r["yes_ask_dollars"])
        require(0 <= bid <= ask <= 1, "invalid price")
        if 0 < bid and ask < 1 and ask - bid <= 0.050000001:
            out.append(
                (
                    key,
                    (
                        *spec,
                        (bid + ask) / 2,
                        0.01 * max(1.0, 100 * (ask - bid)) ** 2 * (1 + age / 60),
                    ),
                )
            )
    return [row for _, row in sorted(out)]


def read(pages, tag, deadline):
    quotes = []
    coverage = {}
    for series in SERIES:
        page = pages.get(series, dict(error="missing"))
        if "error" in page:
            coverage[series] = page["error"]
            continue
        try:
            rows = decode_page(series, tag, page, deadline)
        except (ValueError, KeyError, RuntimeError, TypeError, IndexError, OverflowError) as exc:
            coverage[series] = str(exc)[:100]
            continue
        coverage[series] = len(rows)
        quotes.extend(rows)
    return quotes, coverage
