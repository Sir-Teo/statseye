"""Secondary historical exchange comparison for winners, margins and totals."""

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, load, require
from research.arena.metrics import binary, intervals, losses
from statseye.nba_feeds import Catalog

from .archive import PLAN, ROOT, Fetch, check, events, quote
from .counts import BASE

EXT = "b9e53b51ddcb22d6e2cdd410920b0fcd230d46b62500ada90f96059e693f4649"


def verify():
    check()
    require(checksum(Path(__file__).with_name("extension.md")) == EXT, "D2 plan")


def decode(r, series, tag):
    key = r["ticker"]
    prefix = series + "-" + tag + "-"
    if not key.startswith(prefix) or r["market_type"] != "binary":
        return None
    suffix = key[len(prefix) :]
    if series == "KXNBAGAME":
        return ("winner", 0.0, 1) if suffix == tag[-3:] else None
    line = r["floor_strike"]
    if r["strike_type"] != "greater" or line % 1 != 0.5:
        return None
    if series == "KXNBATOTAL":
        if suffix == str(int(line + 0.5)):
            return "total", line, 1
    elif series == "KXNBASPREAD":
        m = re.fullmatch(r"([A-Z]{3})([0-9]+)", suffix)
        if m and m[1] in (tag[-3:], tag[-6:-3]) and int(m[2]) == line + 0.5:
            return "margin", line, 1 if m[1] == tag[-3:] else -1
    return None


def batches(index):
    left = right = 0
    # Bound both ticker count and candle count, even across different tip times.
    batch = {}
    for key in sorted(index, key=lambda k: (index[k][1], k)):
        _, cut, kind, _, _, _ = index[key]
        start = cut - (4200 if kind == "winner" else 600)
        if batch and (
            len(batch) >= 90 or (len(batch) + 1) * ((cut - min(left, start)) // 60 + 1) > 9500
        ):
            yield batch, left, right
            batch = {}
        left = min(start, left) if batch else start
        right = cut
        batch[key] = index[key]
    if batch:
        yield batch, left, right


def acquire(d):
    fetch = Fetch()
    schedule = events(d, Catalog(BASE.parent / "nba", 2027))
    index = {}
    counts = Counter()
    for series in ("KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL"):
        cursor = ""
        for _ in range(100):
            page = fetch.get(
                series_ticker=series,
                limit=1000,
                min_close_ts=1792454400,
                max_close_ts=1797138000,
                **({"cursor": cursor} if cursor else {}),
            )
            for r in page["markets"]:
                tag = r["event_ticker"].split("-", 1)[1]
                if tag not in schedule:
                    continue
                event, cut = schedule[tag]
                opened = datetime.fromisoformat(r["open_time"]).timestamp()
                spec = decode(r, series, tag)
                if spec and opened <= cut:
                    key = r["ticker"]
                    require(key not in index, "duplicate")
                    index[key] = (event, cut, *spec, opened)
                    counts[spec[0]] += 1
            cursor = page["cursor"]
            if not cursor:
                break
        require(not cursor, "incomplete series")
    print(counts, flush=True)
    rows = []
    for n, (batch, left, right) in enumerate(batches(index)):
        markets = fetch.get(
            "/candlesticks",
            market_tickers=",".join(batch),
            start_ts=left,
            end_ts=right,
            period_interval=1,
        )["markets"]
        seen = set()
        for r in markets:
            key = r["market_ticker"]
            require(key in batch and key not in seen, "wrong response")
            seen.add(key)
            event, cut, kind, line, side, opened = batch[key]
            pair = quote(r["candlesticks"], cut)
            if pair:
                early = (
                    quote(r["candlesticks"], cut - 3600)
                    if kind == "winner" and opened <= cut - 3600
                    else None
                )
                rows.append([event, cut, kind, line, side, key, *pair, early])
        if n % 50 == 0:
            print(n, len(fetch.hashes), len(rows), flush=True)
    (ROOT / "gamebook.json").write_text(json.dumps(rows))
    (ROOT / "game-archive.json").write_text(
        json.dumps(
            dict(
                raw=fetch.hashes,
                counts=counts,
                quotes=checksum(ROOT / "gamebook.json"),
                plan=PLAN,
                extension=EXT,
            ),
            sort_keys=True,
        )
    )


def normalize(bid, ask):
    return ask / (ask + 1 - bid)


def order(price, width, line, key):
    return (round(abs(price - 0.5), 12), round(width, 12), line, key)


def evaluate(d):
    ref = json.loads((ROOT / "game-archive.json").read_text())
    require(ref["quotes"] == checksum(ROOT / "gamebook.json"), "changed game quotes")
    kept = {}
    for row in json.loads((ROOT / "gamebook.json").read_text()):
        event, cut, kind, line, side, key, bid, ask, age, earlier = row
        rank = order(normalize(bid, ask), ask - bid, line, key)
        if (event, kind) not in kept or rank < kept[event, kind][0]:
            kept[event, kind] = (rank, row)
    ids = {g: i for i, g in enumerate(d["event"])}
    with np.load(BASE / "games-nba.npz") as games:
        wins = dict(zip(games["event"], games["incumbent"], strict=True))
    report = {}
    with np.load(ROOT / "team-nba.npz") as team:
        require(np.array_equal(team["event"], d["event"]), "alignment")
        for kind in ("winner", "total", "margin"):
            if kind != "winner":
                truth = team["totals"] if kind == "total" else d["margin"]
                mu = team["total_lagged" if kind == "total" else "margin_control"]
                train = np.isin(d["year"], [2025, 2026])
                resid = truth[train] - mu[train]
                require(np.isfinite(resid).all(), "missing calibration scores")
            rows = []
            for (event, t), (_, row) in kept.items():
                if t != kind:
                    continue
                _, cut, _, line, side, _, bid, ask, age, earlier = row
                i = ids[event]
                require(d["cut"][i] == cut and d["year"][i] == 2027, "cutoff")
                if kind == "winner":
                    actual = d["margin"][i] > 0
                    p = wins[event]
                else:
                    actual = truth[i] > side * line
                    p = (0.5 + np.sum(mu[i] + resid > side * line)) / (len(resid) + 1)
                q = normalize(bid, ask)
                rows.append(
                    [
                        cut,
                        actual,
                        p,
                        q if side == 1 else 1 - q,
                        ask - bid,
                        age,
                        normalize(*earlier[:2]) if earlier else np.nan,
                    ]
                )
            cut, y, p, q, width, age, early = np.array(rows).T
            year = np.full(len(y), 2027)
            models = dict(independent=p, blend=0.5 * (p + q))
            out = dict(
                n=len(y),
                mean_width=float(width.mean()),
                mean_age=float(age.mean()),
                scores={k: binary(v, y) for k, v in dict(market=q, **models).items()},
                brier=intervals(
                    year, cut, (q - y) ** 2, {k: (v - y) ** 2 for k, v in models.items()}
                ),
                log_loss=intervals(
                    year, cut, losses(q, y), {k: losses(v, y) for k, v in models.items()}
                ),
            )
            if kind == "winner":
                b = np.isfinite(early)
                out["movement"] = dict(
                    n=int(b.sum()),
                    early=binary(early[b], y[b]),
                    late=binary(q[b], y[b]),
                    mean_move=float(np.abs(early[b] - q[b]).mean()),
                    paired=intervals(
                        year[b], cut[b], (early[b] - y[b]) ** 2, {"late": (q[b] - y[b]) ** 2}
                    ),
                )
            report[kind] = out
    return report


if __name__ == "__main__":
    verify()
    data = load(BASE, "nba")
    acquire(data)
    result = dict(plan=PLAN, extension=EXT, comparisons=evaluate(data))
    (ROOT / "game-results.json").write_text(json.dumps(result, indent=2, allow_nan=False))
