"""W631: is an injury report already in the price when it is printed? With minute prices.

The exchange's bars for the last 93 minutes before each NBA game were kept by an earlier study.
Each report in that time is put to the shipped filter, with what it knew then, and the change in
the margin it expects is held against how the price of the home side moved before and after.

    python -m research.climb.tick design     # 2025-26 only. This season's games were not looked at.
    python -m research.climb.tick verify
"""

import gzip
import json
import sys
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist

import numpy as np

from statseye.skill import Skill

from .data import KEY, nba
from .model import _contest, prepared, settings
from .rotation import CHANCE, _factors, attach

HERE = Path(__file__).parent
RESULT = HERE / "results35.json"
WIDE, LEAST, OLD, BROAD = 13.0, 0.3, 300.0, 0.05
norm = NormalDist()
FILES = {2026: ("previous_games", "winners/bars"), 2027: ("games", "winners/latest")}


def bars(year):
    """By game: when each bar closed, and the middle of its two prices in points for the home side."""
    names, folder = FILES[year]
    rows = json.loads(Path(f".data/realtime/{names}.json").read_text())["rows"]
    event = {r["ticker"]: e for e, r in rows.items()}
    out = defaultdict(dict)
    for path in sorted(Path(".data", folder).glob("*.gz")):
        body = json.loads(gzip.decompress(path.read_bytes()))
        for m in body.get("markets") or [dict(body, market_ticker=body.get("ticker"))]:
            e = event.get(m["market_ticker"])
            if e is None:
                continue
            for b in m["candlesticks"]:
                bid, ask = (float(b[k].get("close_dollars", b[k].get("close")) or 0) for k in ("yes_bid", "yes_ask"))
                if 0 < bid < ask < 1 and ask - bid <= BROAD + 1e-9:
                    out[e][b["end_period_ts"]] = WIDE * norm.inv_cdf((bid + ask) / 2)
    return {e: sorted(v.items()) for e, v in out.items()}


def reports(year):
    """What the filter makes of every report of the last 90 minutes, knowing only what it could."""
    v = json.loads((HERE / "frozen.json").read_text())["settings"]["nba"]
    assert not v.get("live")
    first = [m for m in nba(True, KEY) if m.season == year]
    at, asks = defaultdict(list), defaultdict(list)
    for m in first:
        at[m.cut].append((m.event, m.tip, m.neutral, m.home[0][0], m.away[0][0]))

    def seen(stop, book, news):
        for event, tip, neutral, h, a in at[stop]:
            mine = [x for x in news[event] if x[2] in (h, a) and x[0] < tip]
            for p, t in {(p, t) for when, p, t, _ in mine if when <= tip - 1800}:
                book.join(p, t)
            times = sorted({x[0] for x in mine})
            old = None
            for when in times:
                now = {p: CHANCE.get(s, 1.0) for w, p, _, s in mine if w <= when}
                if when > tip - 5400 and old is not None and now != old:
                    pair = []
                    for status in (old, now):
                        sides = [book.expected(t, status) for t in (h, a)]
                        home, away = ([(t, "team", 1.0), *((f"p:{p}", "player", x / 48) for p, x in s.items())]
                                      for t, s in zip((h, a), sides, strict=True))
                        m = type("M", (), dict(event=event, cut=tip - 1800, season=year, neutral=neutral, long=False))
                        pair.append(_contest(m, home + [(h, "edge", 1.0)], away, _factors(book, *sides)))
                    asks[event].append((when, pair))
                old = now

    rows = attach(True, KEY, stops=sorted(at), seen=seen)
    model, out = Skill(settings(v), v.get("forget")), []
    ready = prepared(rows)
    waiting, cursor = sorted(ready, key=lambda r: (r[0].ready, r[0].event)), 0
    for m, _, _ in ready:
        while waiting[cursor][0].ready <= m.cut:
            r, _, came = waiting[cursor]
            model.learn(came, r.margin, None if r.line != r.line else r.line, r.measures)
            cursor += 1
        for when, (before, after) in asks.get(m.event, ()):
            a, b = (model.forecast(x).mean for x in (before, after))
            out.append(dict(event=m.event, tip=m.tip, at=when, news=b - a, model=b, won=m.margin > 0))
    return out


def price(series, at):
    i = bisect_right(series, (at, np.inf)) - 1
    return series[i][1] if i >= 0 and at - series[i][0] <= OLD else np.nan


def slope(x, y, who, seed=631):
    ok = np.isfinite(x) & np.isfinite(y)
    x, y, who = x[ok], y[ok], who[ok]
    names, at = np.unique(who, return_inverse=True)
    xy, xx = np.bincount(at, x * y), np.bincount(at, x * x)
    draw = np.random.default_rng(seed).integers(0, len(names), (5_000, len(names)))
    many = xy[draw].sum(1) / xx[draw].sum(1)
    return dict(slope=float(xy.sum() / xx.sum()), interval=[float(v) for v in np.quantile(many, (0.025, 0.975))],
                reports=int(ok.sum()), games=len(names))


SPANS = ((-60, -30), (-30, -15), (-15, -5), (-5, 0), (0, 2), (2, 5), (5, 15), (15, 30), (2, 999), (5, 999))


def measure(year=2026):
    books, got = bars(year), [r for r in reports(year) if abs(r["news"]) >= LEAST]
    x, who = np.array([r["news"] for r in got]), np.array([r["event"] for r in got])

    def at(minutes):
        return np.array([price(books.get(r["event"], []), min(r["tip"] - 120, r["at"] + 60 * minutes)) for r in got])

    body = {f"{a} to {b if b < 999 else 'the end'}": slope(x, at(b) - at(a), who) for a, b in SPANS}
    left, big = at(999) - at(2), abs(x) >= 1.5
    body["for each point apart, 2 to the end"] = slope(np.array([r["model"] for r in got]) - at(2), left, who)
    body["news of 1.5 points and more, 2 to the end"] = slope(x[big], left[big], who[big])
    body["counted"] = dict(games=len(books), reports=len(got), typical=float(np.median(abs(x))))
    return body


if __name__ == "__main__":
    if sys.argv[1] == "design":
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(f"{k:44}", {a: np.round(b, 3).tolist() for a, b in v.items()})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W631 count with minute prices", worst)
        if worst > 1e-9:
            raise SystemExit("the W631 count is not reproduced")
