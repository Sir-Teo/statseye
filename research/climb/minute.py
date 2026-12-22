"""W631, a look: does an NBA price move before or after an injury report can be read?

The live collector wrote down prices about once a minute and every injury report with the time it
came, from December 13 to 20, 2026. No result of those games and no forecast of the live trial is
read here. The shipped NBA filter, as it stood after the games to December 12, says in points what
each report changed. Then: how far did the price go the same way, before the report and after?

What counts was fixed before any number was seen: the move from when the report was received to 30
minutes later, or to the last price before the start, for each point the filter makes of the news.
Whole games are resampled.

The answer was that the price goes on moving for 14 minutes. Looked into afterwards, the feed
itself renews each game's price only every 15 minutes, so it cannot tell. ``tick`` can.

    python -m research.climb.minute look
    python -m research.climb.minute verify
"""

import json
import sqlite3
import sys
from bisect import bisect_right
from datetime import datetime
from pathlib import Path
from statistics import NormalDist

import numpy as np

from statseye.skill import Contest, Skill

from .data import KEY
from .model import _contest, prepared, settings
from .rotation import CHANCE, _factors, attach

HERE = Path(__file__).parent
LEDGER, RESULT = Path(".data/live/observations.sqlite"), HERE / "results34.json"
END = datetime.fromisoformat("2026-12-13T15:00:00+00:00").timestamp()
WIDE = 13.0
"""Points in one normal unit of a chance to win, as elsewhere in this study."""
LEAST = 0.3
"""Reports that the filter makes less of than this many points are left out."""
OLD = 600.0
norm = NormalDist()


def stamp(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def ledger():
    """By game: its start and sides, its prices in points for the home side, and its reports."""
    db = sqlite3.connect(f"file:{LEDGER.resolve()}?mode=ro&immutable=1", uri=True)
    out = {}
    ask = "select event, body from facts where kind=? and subject=? order by event, revision"
    for event, body in db.execute(ask, ("schedule", "_")):
        v = json.loads(body)["value"]
        if v:  # How a game stands is on file too and is not looked at.
            out.setdefault(event, dict(prices=[], reports=[])).update(
                tip=stamp(v["starts_at"]), sides=v["participants"], neutral=v["neutral"])
    for event, body in db.execute(ask, ("price_quote", "espn.100.moneyline")):
        v = json.loads(body)
        if v["value"]:
            a, h = (1 / v["value"]["odds"][k] for k in ("away", "home"))
            out[event]["prices"].append((stamp(v["received_at"]), WIDE * norm.inv_cdf(h / (a + h))))
    for event, body in db.execute(ask, ("availability", "_")):
        v = json.loads(body)
        if v["value"]:
            out[event]["reports"].append((stamp(v["published_at"]), stamp(v["received_at"]), v["value"]))
    db.close()
    return out


def ready():
    """The shipped filter and the rotations after every game on file."""
    v = json.loads((HERE / "frozen.json").read_text())["settings"]["nba"]
    kept = {}
    rows = attach(True, KEY, stops=[END], seen=lambda at, book, news: kept.update(book=book))
    model = Skill(settings(v), v.get("forget"))
    for r, _, came in sorted(prepared(rows), key=lambda r: (r[0].ready, r[0].event)):
        if r.ready <= END:
            model.learn(came, r.margin, None if r.line != r.line else r.line, r.measures)
    return model, kept["book"]


def told(model, book, event, g, status):
    """The margin the filter expects, in points, with this many of each side's players to be had."""
    h, a = map(str, g["sides"])
    sides = [book.expected(t, status) for t in (h, a)]
    home, away = ([(t, "team", 1.0), *((f"p:{p}", "player", x / 48) for p, x in side.items())]
                  for t, side in zip((h, a), sides, strict=True))
    m = type("M", (), dict(event=event, cut=max(END, g["tip"] - 1800), season=2027, neutral=g["neutral"], long=False))
    ask: Contest = _contest(m, home + [(h, "edge", 1.0)], away, _factors(book, *sides))
    return model.forecast(ask).mean


def reports():
    model, book = ready()
    out = []
    for event, g in sorted(ledger().items()):
        if not g["prices"] or not g["reports"]:
            continue
        old = None
        for published, received, value in g["reports"]:
            ours = {str(t) for t in g["sides"]}
            now = {p: x for p, x in value["players"].items() if str(x["team_id"]) in ours}
            full = {t for t, c in value["coverage"].items() if c == "reported"}
            if old and received < g["tip"]:
                # A side's first report names those long known to be out, and is no news.
                was = {p: CHANCE.get(x["status"], 1.0) for p, x in old[0].items()}
                new = {p: CHANCE.get(x["status"], 1.0) if str(x["team_id"]) in old[1] else was.get(p, 1.0)
                       for p, x in now.items()}
                fresh = {p: v for p, v in was.items() if p not in new and str(old[0][p]["team_id"]) not in full}
                new |= fresh
                if any(new.get(p, 1.0) != was.get(p, 1.0) for p in {*new, *was}):
                    # Those only just named are dressed as they were before, on both sides.
                    late = {p: CHANCE.get(x["status"], 1.0) for p, x in now.items() if str(x["team_id"]) not in old[1]}
                    before, after = (told(model, book, event, g, late | s) for s in (was, new))
                    out.append(dict(event=event, published=published, received=received, tip=g["tip"],
                                    news=after - before, model=after))
            old = now, full
    return out


def price(series, at):
    """The last price received by then, if it is no older than ten minutes."""
    i = bisect_right(series, (at, np.inf)) - 1
    return series[i][1] if i >= 0 and at - series[i][0] <= OLD else np.nan


SPANS = {"60 to 15 minutes before it was printed": ("published", -3600, "published", -900),
         "the 15 minutes before": ("published", -900, "published", 0),
         "from printed to received": ("published", 0, "received", 0),
         "5 minutes after it was received": ("received", 0, "received", 300),
         "5 to 30 minutes after": ("received", 300, "received", 1800),
         "30 minutes after it was received": ("received", 0, "received", 1800)}


def slope(x, y, who, seed=631):
    ok = np.isfinite(y)
    x, y, who = x[ok], y[ok], who[ok]
    names, at = np.unique(who, return_inverse=True)
    xy, xx = np.bincount(at, x * y), np.bincount(at, x * x)
    draw = np.random.default_rng(seed).integers(0, len(names), (10_000, len(names)))
    many = xy[draw].sum(1) / xx[draw].sum(1)
    return dict(slope=float(xy.sum() / xx.sum()), interval=[float(v) for v in np.quantile(many, (0.025, 0.975))],
                reports=int(ok.sum()), games=len(names))


def measure():
    books = {e: sorted(g["prices"]) for e, g in ledger().items()}
    got = [r for r in reports() if abs(r["news"]) >= LEAST]
    x, who = np.array([r["news"] for r in got]), np.array([r["event"] for r in got])
    body = {}
    for name, (a, da, b, db) in SPANS.items():
        y = np.array([price(books[r["event"]], min(r["tip"], r[b] + db)) - price(books[r["event"]], r[a] + da)
                      for r in got])
        body[name] = slope(x, y, who)
    now = np.array([price(books[r["event"]], r["received"]) for r in got])
    last = np.array([price(books[r["event"]], r["tip"]) for r in got])
    body["from received to the start"] = slope(x, last - now, who)
    gap = np.array([r["model"] for r in got]) - now
    ok = np.isfinite(gap)
    body["to the start, for each point the filter and the price are apart"] = slope(gap[ok], (last - now)[ok], who[ok])
    # Added once the first numbers had been seen: how often the feed says anything new.
    late = np.array([price(books[r["event"]], min(r["tip"], r["received"] + 960)) for r in got])
    body["from 16 minutes after it was received to the start"] = slope(x, last - late, who)
    tips, apart, polls = {e: g["tip"] for e, g in ledger().items()}, [], []
    for e, s in books.items():
        polls += list(np.diff([t for t, _ in s]) / 60)
        apart += list(np.diff([b[0] for a, b in zip(s, s[1:], strict=False)
                               if abs(a[1] - b[1]) > 1e-9 and b[0] < tips[e]]) / 60)
    body["the feed"] = dict(minutes_between_polls=float(np.median(polls)), least_minutes_between_changes=float(min(apart)),
                            changes=len(apart))
    body["counted"] = dict(reports=len(got), games=len(set(who)), typical=float(np.median(abs(x))), largest=float(abs(x).max()),
                           wait=float(np.median([r["received"] - r["published"] for r in got])))
    return body


if __name__ == "__main__":
    if sys.argv[1] == "look":
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(f"{k:66}", {a: np.round(b, 3).tolist() for a, b in v.items()})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W631 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W631 count is not reproduced")
