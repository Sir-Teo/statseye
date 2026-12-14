"""Calendar- and team-matched NBA home winner history."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.execution.bars import parse, path
from research.frontier.archive import Fetch
from research.prior.archive import Cache
from research.prior.select import catalog
from research.walkforward.longrun import sample
from statseye.nba_feeds import ET

HERE = Path(__file__).parent
ROOT = Path(".data/winners")


def schedule(d):
    codes = {v: k for k, v in catalog().teams.items()}
    out = {}
    for i in np.flatnonzero((d["year"] >= 2025) & np.isfinite(d["ready"])):
        tip = datetime.fromtimestamp(d["cut"][i] + 1800, ET)
        tag = f"{tip:%y%b%d}{codes[d['away'][i]]}{codes[d['home'][i]]}".upper()
        key = f"KXNBAGAME-{tag}-{tag[-3:]}"
        require(key not in out, "ambiguous game")
        out[key] = dict(
            cut=int(d["cut"][i]), event=str(d["event"][i]), year=int(d["year"][i]), ticker=key
        )
    require(len(out) == 2815, "season schedule")
    return out


def select(fetch, scheduled, old):
    cursor = ""
    selected = {}
    counts = Counter()
    for _ in range(30):
        params = dict(series_ticker="KXNBAGAME", limit=1000)
        if not old:
            params.update(min_close_ts=1792454400, max_close_ts=1797138000)
        if cursor:
            params["cursor"] = cursor
        page = fetch.get(**params)
        for r in page["markets"]:
            k = r["ticker"]
            if k not in scheduled:
                counts["other"] += 1
                continue
            require(
                k not in selected
                and k.rsplit("-", 1)[0] == r["event_ticker"]
                and r["market_type"] == "binary",
                "contract",
            )
            spec = scheduled[k]
            require(old == (spec["year"] < 2027), "wrong archive")
            opened = datetime.fromisoformat(r["open_time"]).timestamp()
            if opened > spec["cut"]:
                counts["late"] += 1
                continue
            paid = r.get("settlement_value_dollars")
            selected[k] = dict(
                spec,
                opened=opened,
                paid=float(paid) if paid is not None and r["status"] == "finalized" else None,
            )
            counts[str(spec["year"])] += 1
        cursor = page.get("cursor")
        if not cursor:
            break
    require(not cursor, "incomplete series")
    return selected, counts


def at(bars, t, opened):
    if t < opened:
        return [np.nan] * 3
    key = max((end for end in bars if 0 <= t - end <= 120 and end >= opened), default=None)
    if key is None:
        return [np.nan] * 3
    yes, no = parse(bars[key])[0]
    return [(1 + yes - no) / 2, yes + no - 1, t - key]


def parse_one(row, data):
    bars = data["candlesticks"]
    lookup = {v["end_period_ts"]: v for v in bars}
    require(
        len(lookup) == len(bars) and data.get("ticker", data.get("market_ticker")) == row["ticker"],
        "wrong market",
    )
    t = row["cut"]
    lead = [at(lookup, t + 60 * j, row["opened"]) for j in (-60, -30, 0, 25)]
    prices, _, seen, _ = path(bars, t)
    return dict(**row, lead=lead, prices=prices, seen=seen)


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    scheduled = schedule(sample())
    meta = Cache(ROOT / "meta")
    recent = Fetch()
    recent.folder = ROOT / "latest"
    recent.folder.mkdir(exist_ok=True)
    earlier, count = select(meta, scheduled, True)
    current, more = select(recent, scheduled, False)
    print(count, more, flush=True)
    cache = Cache(ROOT / "bars", delay=0.25)
    rows = []
    for i, k in enumerate(sorted(earlier), 1):
        spec = earlier[k]
        t = spec["cut"]
        data = cache.get(
            "/" + k + "/candlesticks", start_ts=t - 3780, end_ts=t + 1500, period_interval=1
        )
        rows.append(parse_one(spec, data))
        if i % 100 == 0:
            print(i, len(earlier), flush=True)
    for t in sorted({r["cut"] for r in current.values()}):
        keys = sorted(k for k, v in current.items() if v["cut"] == t)
        batch = recent.get(
            "/candlesticks",
            market_tickers=",".join(keys),
            start_ts=t - 3780,
            end_ts=t + 1500,
            period_interval=1,
        )
        got = {v["market_ticker"]: v for v in batch["markets"]}
        require(len(got) == len(batch["markets"]) and set(got) == set(keys), "recent coverage")
        rows.extend(parse_one(current[k], got[k]) for k in keys)
    rows.sort(key=lambda r: (r["cut"], r["event"]))
    columns = {
        k: np.array([v[k] for v in rows], dtype=float if k == "paid" else None) for k in rows[0]
    }
    np.savez(ROOT / "quotes.npz", **columns)
    manifest = ROOT / "sources.json"
    manifest.write_text(
        json.dumps(
            dict(meta=meta.hashes, history=cache.hashes, current=recent.hashes), sort_keys=True
        )
    )
    result = dict(
        plan=checksum(HERE / "plan.md"),
        inputs=checksum(manifest),
        quotes=checksum(ROOT / "quotes.npz"),
        earlier=count,
        current=more,
        contracts=len(rows),
        usable=int(np.isfinite(columns["lead"][:, 2, 0]).sum()),
    )
    (ROOT / "archive.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    run()
