"""Later public transactions on the W40 schedule."""

import json
import re
from collections import Counter, defaultdict
from datetime import datetime

from research.arena.data import checksum, require
from research.bridge.meta import ROOT as W40
from statseye.exchange import SERIES
from statseye.nba_feeds import Catalog

from .extend import eastern
from .sample import candidates
from .source import HERE, ROOT, Cache, definitions, stream, write


def schedule():
    pin = json.loads((HERE.parent / "bridge/extra.json").read_text())
    path = W40 / "later_games.json"
    require(checksum(path) == pin["games"], "calendar drift")
    games = json.loads(path.read_text())
    return {g["tag"]: dict(event=k, tip=g["tip"], date=g["date"]) for k, g in games.items()}


def sample(fetch, games):
    starts = {g["tip"] - lead * 60 for g in games.values() for lead in range(10, 91, 10)}
    rows = []
    counts = Counter()
    seen = set()
    total = 0
    for n, (t, trades, info) in enumerate(stream(fetch, starts), 1):
        lookup = {}
        for m in info.values():
            for leg in m.get("mve_selected_legs") or ():
                key = leg["market_ticker"]
                parts = key.split("-")
                if len(parts) == 4 and parts[0] in SERIES and parts[1] in games:
                    g = games[parts[1]]
                    if g["date"] == eastern(t) and g["tip"] >= t + 600:
                        lookup[key] = g["tip"]
        total += len(trades)
        rows.extend(candidates(trades, info, lookup, t, counts, seen))
        if n % 10 == 0:
            print(n, len(starts), len(rows), len(fetch.hashes), flush=True)
    require(
        sum(counts.values()) == total and len({r["ticker"] for r in rows}) == len(rows),
        "sample drift",
    )
    return rows, dict(windows=len(starts), trades=total, counts=dict(counts))


def question(m, games, cat):
    key = m["ticker"]
    series, tag, who, strike = key.split("-")
    name = re.fullmatch(r"(.+): ([1-9][0-9]*)\+", m["yes_sub_title"])
    require(
        m["market_type"] == "binary"
        and m["event_ticker"] == series + "-" + tag
        and m["strike_type"] == "greater"
        and who[:3] in (tag[-6:-3], tag[-3:])
        and name
        and name[2] == strike
        and m["floor_strike"] == int(strike) - 0.5,
        "invalid leg",
    )
    opened = datetime.fromisoformat(m["open_time"]).timestamp()
    paid = float(m["settlement_value_dollars"]) if m["status"] == "finalized" else None
    return dict(
        event=games[tag]["event"],
        player=cat.player(name[1]),
        stat=SERIES[series],
        strike=int(strike),
        opened=opened,
        paid=paid,
    )


def candles(fetch, rows, spec):
    wanted = defaultdict(set)
    for r in rows:
        for key, _ in r["legs"]:
            if spec[key]["opened"] <= r["cut"]:
                wanted[r["cut"]].add(key)
    for t, keys in sorted(wanted.items()):
        ordered = sorted(keys)
        for i in range(0, len(ordered), 90):
            part = ordered[i : i + 90]
            markets = fetch.read(
                "/candlesticks",
                market_tickers=",".join(part),
                start_ts=t - 240,
                end_ts=t,
                period_interval=1,
            )["markets"]
            require(
                len(markets) == len(part) and {m["market_ticker"] for m in markets} == set(part),
                "bar panel",
            )
            for m in markets:
                require(
                    all(t - 240 <= v["end_period_ts"] <= t for v in m["candlesticks"]), "bar time"
                )
                yield t, m["market_ticker"], m


def data(fetch):
    games = schedule()
    rows, coverage = sample(fetch, games)
    cat = Catalog(ROOT.parent / "nba", 2027)
    keys = {key for r in rows for key, _ in r["legs"]}
    spec = {m["ticker"]: question(m, games, cat) for m in definitions(fetch, keys)}
    bars = list(candles(fetch, rows, spec))
    return rows, spec, bars, coverage


def run():
    fetch = Cache()
    rows, spec, bars, coverage = data(fetch)
    result = dict(
        coverage=coverage,
        n=len(rows),
        contracts=len(spec),
        bars=len(bars),
        protocol=checksum(HERE / "later.md"),
        calendar=checksum(W40 / "later_games.json"),
        catalog={
            k: checksum(ROOT.parent / "nba" / k)
            for k in ("player_seasons-2027.parquet", "team_seasons-2027.parquet")
        },
    )
    write(ROOT / "later.json", dict(result, raw=fetch.hashes))
    print(result)


if __name__ == "__main__":
    run()
