"""W326. Exact date, home and away. Keep both source formats separate."""

import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.execution.bars import parse
from research.frontier.archive import Fetch
from research.prior.archive import Cache
from statseye.nba_feeds import ET

from .data import HERE, PLAN, ROOT, schedule

START, END = 75, 300


def ticker(g):
    def code(k):
        return {"LA": "LAR" if g["year"] == 2026 else "LA", "JAX": "JAC"}.get(k, k)

    h, a = code(g["home"]), code(g["away"])
    day = datetime.fromtimestamp(g["tip"], ET)
    return f"KXNFLGAME-{day:%y%b%d}{a}{h}-{h}".upper()


def lookup():
    current = Fetch()
    current.folder = ROOT / "new"
    current.folder.mkdir(exist_ok=True, parents=True)
    archive = Cache(ROOT / "old")
    lookup = {}
    for c in (current, archive):
        page = c.get(series_ticker="KXNFLGAME", limit=1000)
        require(not page.get("cursor"), "incomplete market catalog")
        for r in page["markets"]:
            key = r["ticker"]
            if r["status"] != "finalized":
                continue
            if key in lookup:
                require(
                    lookup[key][1]["settlement_value_dollars"] == r["settlement_value_dollars"],
                    "inconsistent payout",
                )
                continue
            lookup[key] = (c, r)
    return lookup, current, archive


def run():
    games = {k: r for k, r in schedule().items() if r["year"] >= 2025}
    markets, c, a = lookup()
    out = np.full((len(games), END + 1, 5), np.nan)
    rows = {}
    missing = []
    for i, (event, g) in enumerate(games.items()):
        key = ticker(g)
        if key not in markets:
            missing.append(event)
            continue
        client, m = markets[key]
        require(
            m["event_ticker"] == key.rsplit("-", 1)[0]
            and float(m["settlement_value_dollars"]) == 0.5 + 0.5 * np.sign(g["h"] - g["a"]),
            "wrong payout " + key,
        )
        tip = g["tip"]
        args = dict(start_ts=tip + 60 * START, end_ts=tip + 60 * END, period_interval=1)
        if client is c:
            page = c.get("/candlesticks", market_tickers=key, **args)
            require(
                len(page["markets"]) == 1 and page["markets"][0]["market_ticker"] == key,
                "changed ticker",
            )
            body = page["markets"][0]
        else:
            body = a.get("/" + key + "/candlesticks", **args)
            require(body["ticker"] == key, "historical contract")
        seen = set()
        for bar in body["candlesticks"]:
            j, extra = divmod(bar["end_period_ts"] - tip, 60)
            require(not extra and START <= j <= END and j not in seen, "off grid or repeated")
            seen.add(j)
            close, worst, volume = parse(bar)
            require(not volume < 0, "bad volume")
            out[i, j] = *close, *worst, volume
        rows[event] = dict(ticker=key, bars=len(seen), historical=client is a)
        if i % 25 == 0:
            print(i, event, len(seen), flush=True)
    path = ROOT / "prices.npz"
    np.savez_compressed(path, event=np.array(list(games)), book=out)
    print("matched", len(rows), "missing", missing, flush=True)
    write(
        ROOT / "prices.json",
        dict(
            plan=PLAN,
            current=c.hashes,
            archive=a.hashes,
            file=checksum(path),
            rows=rows,
            missing=missing,
        ),
    )


def load():
    path = ROOT / "prices.npz"
    pin = json.loads((HERE / "prices.json").read_text())
    require(pin["file"] == checksum(path) and pin["plan"] == PLAN, "quote mismatch")
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
