"""W338. Freeze the halftime decision before examining price availability."""

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.execution.bars import parse
from research.frontier.archive import Fetch
from research.lateprops import pricing
from research.realtime import acquire
from statseye.feedclock import FeedClock

HERE = Path(__file__).parent
ROOT = Path(".data/intermission")
PLAN = "4aa865ae8f6bfd18d7b5324aacc544111c7fd03634117860c0774f3ecbf69a27"


def timestamp(play):
    if not play.get("wallclock"):
        return None
    t = datetime.fromisoformat(play["wallclock"])
    require(t.tzinfo is not None, "time zone missing")
    return t.timestamp()


def marker(plays):
    for n, p in enumerate(plays):
        if p["period"]["number"] > 2:
            break
        if p["period"]["number"] == 2 and p["type"]["text"] == "End Period":
            clock = FeedClock(timestamp(v) for v in plays[: n + 1])
            if len(clock.stamps) != n + 1:
                return None
            at = 60 * (int((clock.released[-1] + 5) // 60) + 3)
            return n, at
    return None


def summaries(prefix):
    src = acquire.HERE / (prefix + "games.json")
    ref = json.loads((acquire.HERE / (prefix + "archive.json")).read_text())
    require(ref["games"] == checksum(src), "play manifest changed")
    games = json.loads(src.read_text())
    for event, g in games["rows"].items():
        pins = {}
        body = acquire.get(g["id"], pins)
        require(
            pins[g["id"]] == games["pins"][g["id"]] and body["header"]["id"] == g["id"],
            "summary changed",
        )
        yield event, g, body


def cuts():
    rows = {}
    for prefix in ("previous_", ""):
        for event, g, j in summaries(prefix):
            plays = j["plays"]
            obs = marker(plays)
            if obs is None:
                rows[event] = dict(at=0)
                continue
            end, t = obs
            require(marker(plays[: end + 1]) == obs, "suffix leak")
            stamps = [timestamp(p) for p in plays]
            feed = FeedClock(stamps)
            loc = feed.as_of(t, lag=5)
            elapsed = t - g["tip"]
            require(loc is not None and loc >= end, "invalid clock")
            next_period = [
                stamp
                for p, stamp in zip(plays, stamps, strict=True)
                if p["period"]["number"] >= 3 and stamp is not None
            ]
            # This ex-post timestamp is used only to veto simulated matches.
            rows[event] = dict(
                end=end,
                at=t,
                after=min(next_period, default=0),
                seconds=elapsed,
                credible=1800 < elapsed < 9000,
                reversed=sum(a > b for a, b in zip(stamps[:end], stamps[1 : end + 1], strict=True)),
                live=plays[loc]["period"]["number"] == 2,
            )
    return rows


def batches(at):
    order = np.argsort(at, kind="stable")
    order = order[at[order] > 0]
    start = 0
    while start < len(order):
        end = min(start + 88, len(order))
        while at[order[end - 1]] - at[order[start]] > 36 * 60:
            end -= 1
        yield order[start:end]
        start = end


def extract(bars, at):
    out = np.full((9, 5), np.nan)
    seen = set()
    for bar in bars:
        j, extra = divmod(bar["end_period_ts"] - at, 60)
        require(extra == 0 and j not in seen, "off-grid or duplicated")
        seen.add(j)
        if -3 <= j <= 5:
            close, worst, vol = parse(bar)
            require(not vol < 0, "negative volume")
            out[j + 3] = *close, *worst, vol
    return out


def run():
    require(checksum(HERE / "plan.md") == PLAN, "plan changed")
    ROOT.mkdir(exist_ok=True, parents=True)
    rows = cuts()
    write(ROOT / "cuts.json", rows)
    print("cuts", len(rows), sum(not g["at"] for g in rows.values()), flush=True)
    d = pricing.load()
    keys = d["ticker"]
    require(len(set(keys)) == len(keys) == 84855, "quote identities")
    at = np.array([rows[k]["at"] for k in d["event"]])
    client = Fetch()
    client.folder = ROOT / "raw"
    client.folder.mkdir(exist_ok=True)
    table = np.full((len(keys), 9, 5), np.nan)
    for n, ix in enumerate(batches(at)):
        t = at[ix]
        raw = client.get(
            "/candlesticks",
            market_tickers=",".join(keys[ix]),
            start_ts=int(t.min() - 180),
            end_ts=int(t.max() + 300),
            period_interval=1,
        )
        markets = {r["market_ticker"]: r for r in raw["markets"]}
        require(
            len(markets) == len(raw["markets"]) and set(markets) == set(keys[ix]),
            "missing contracts",
        )
        for i in ix:
            table[i] = extract(markets[keys[i]]["candlesticks"], at[i])
        if n % 40 == 0:
            print(n, len(client.hashes), int(t.min()), flush=True)
    path = ROOT / "book.npz"
    np.savez_compressed(path, ticker=keys, at=at, table=table)
    write(ROOT / "sources.json", client.hashes)
    write(
        ROOT / "archive.json",
        dict(
            plan=PLAN,
            cuts=checksum(ROOT / "cuts.json"),
            pins=checksum(ROOT / "sources.json"),
            sports=checksum(pricing.HERE / "sports.json"),
            file=checksum(path),
            batches=len(client.hashes),
        ),
    )
    print(len(client.hashes), flush=True)


if __name__ == "__main__":
    run()
