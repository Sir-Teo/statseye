"""Independent home winner history and identity-checked player execution bars."""

import gzip
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.frontier.archive import Fetch, events, quote
from research.tight.fetch import D1, batches
from research.tight.fetch import ROOT as F1
from statseye.nba_feeds import Catalog

from .capture import ROOT


def winners():
    fetch = Fetch()
    fetch.folder = ROOT / "games"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    with np.load(".data/arena/nba.npz") as data:
        games = events(data, Catalog(D1.parent / "nba", 2027))
    # Earlier today. Scheduled times and teams from recorded ledger.
    games.update(
        {
            tag: (f"0022600{349 + i}", tip - 1800)
            for i, (tag, tip) in enumerate(
                [
                    ("26DEC13BOSBKN", 1797192000),
                    ("26DEC13TOROKC", 1797193800),
                    ("26DEC13DETIND", 1797199200),
                    ("26DEC13HOUCHI", 1797202800),
                    ("26DEC13LACSAS", 1797206400),
                ]
            )
        }
    )
    data = {}
    batch = {}

    def pull():
        left = min(t for e, t in batch.values()) - 5700
        right = max(t for e, t in batch.values()) + 1740
        r = fetch.get(
            "/candlesticks",
            market_tickers=",".join(batch),
            start_ts=left,
            end_ts=right,
            period_interval=1,
        )
        for m in r["markets"]:
            event, t = batch[m["market_ticker"]]
            require(event not in data, "duplicate game")
            bars = m["candlesticks"]
            data[event] = [
                t + 1800,
                {
                    i: q
                    for i in range(-120, 0)
                    if (q := quote(bars, t + 1800 + 60 * i)) and q[2] <= 120
                },
            ]

    for tag, (event, t) in sorted(games.items(), key=lambda r: r[1][1]):
        if (
            batch
            and (len(batch) + 1) * (126 + (t - min(c for _, c in batch.values())) // 60) > 9000
        ):
            pull()
            batch = {}
        batch["KXNBAGAME-" + tag + "-" + tag[-3:]] = (event, t)
    pull()
    return dict(games=data, hashes=fetch.hashes)


def prices(bars, cut):
    # A quote from before submission cannot count as a post-delay observation.
    out = {}
    for row in bars:
        delay = row["end_period_ts"] - cut
        if delay not in (60, 180, 300, 900, 1500):
            continue
        require(delay not in out, "duplicate end time")
        pair = quote([row], cut + delay)
        out[delay] = [pair[1], 1 - pair[0]] if pair else [np.nan] * 2
    return np.array([out.get(s, [np.nan] * 2) for s in (60, 180, 300, 900, 1500)])


def delayed(d):
    ref = json.loads((Path("research/tight/results.json")).read_text())
    require(checksum(F1 / "archive.json") == ref["archive"], "F1 archive drift")
    lookup = {t: i for i, t in enumerate(d["ticker"])}
    seen = set()
    result = np.full((len(lookup), 5, 2), np.nan)
    archive = json.loads((F1 / "archive.json").read_text())
    for (cut, key, h, _, _), (ts, tickers) in zip(archive, batches(d), strict=True):
        raw = gzip.decompress((F1 / "raw" / (key + ".gz")).read_bytes())
        require(sha256(raw).hexdigest() == h and ts == cut, "F1 batch drift")
        for r in json.loads(raw)["markets"]:
            t = r["market_ticker"]
            require(t in tickers and t not in seen, "wrong execution ticker")
            seen.add(t)
            result[lookup[t]] = prices(r["candlesticks"], cut)
    require(len(lookup) == len(seen) == len(d["ticker"]), "missing execution rows")
    return result


def settlement(d):
    result = {}
    for key, h in json.loads((D1 / "archive.json").read_text())["raw"].items():
        raw = gzip.decompress((D1 / "raw" / (key + ".gz")).read_bytes())
        require(sha256(raw).hexdigest() == h, "settlement hash")
        for r in json.loads(raw)["markets"]:
            if r.get("status") == "finalized" and r.get("settlement_value_dollars") is not None:
                t = r["ticker"]
                require(t not in result, "duplicate settlement")
                result[t] = float(r["settlement_value_dollars"])
    values = np.array([result.get(t, np.nan) for t in d["ticker"]])
    require(
        np.isfinite(values).all() and np.all((values >= 0) & (values <= 1)), "missing settlement"
    )
    return values


if __name__ == "__main__":
    result = winners()
    (ROOT / "winners.json").write_text(json.dumps(result, sort_keys=True))
    print(len(result["games"]), len(result["hashes"]))
