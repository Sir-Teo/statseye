"""W90. Bounded read-only sampling of completed trades and public contract terms."""

import gzip
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, require
from statseye.exchange import BASE

HERE = Path(__file__).parent
ROOT = Path(".data/combinations")


def write(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def panel():
    ref = HERE.parent / "bridge/players.json"
    path = ROOT.parent / "bridge/players.npz"
    require(checksum(path) == json.loads(ref.read_text())["panel"], "W42 drift")
    with np.load(path) as f:
        d = dict(f)
    require(len(np.unique(d["event"])) == 355 and len(np.unique(d["cut"])) == 222, "calendar")
    return d


class Cache:
    def __init__(self):
        self.hashes = {}
        self.after = 0
        self.folder = ROOT / "raw"
        self.folder.mkdir(parents=True, exist_ok=True)

    def read(self, path, **params):
        url = BASE + path + "?" + urlencode(params, safe=",")
        key = hashlib.sha256(url.encode()).hexdigest()
        dest = self.folder / (key + ".gz")
        if dest.exists():
            body = gzip.decompress(dest.read_bytes())
        else:
            require(os.getenv("STATSEYE_OFFLINE") == "0", f"missing input {key}")
            for attempt in range(6):
                time.sleep(max(0, self.after - time.monotonic()))
                self.after = time.monotonic() + 0.28
                try:
                    with urlopen(url, timeout=25) as response:
                        body = response.read(16 << 20)
                    json.loads(body)
                    break
                except (OSError, ValueError) as exc:
                    if attempt == 5 or (
                        isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429
                    ):
                        raise
                    time.sleep(2 ** (attempt + 1))
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(body, compresslevel=1, mtime=0))
            tmp.replace(dest)
        self.hashes[key] = hashlib.sha256(body).hexdigest()
        return json.loads(body)


def page(fetch, t):
    rows = fetch.read("/trades", min_ts=t, max_ts=t + 60, limit=1000)["trades"]
    times = [datetime.fromisoformat(r["created_time"]).timestamp() for r in rows]
    require(
        len(rows) <= 1000
        and times == sorted(times, reverse=True)
        and all(t <= s <= t + 60 for s in times),
        "trade time",
    )
    require(len({r["trade_id"] for r in rows}) == len(rows), "duplicate trade")
    return [r for r, s in zip(rows, times, strict=True) if s > t]


def definitions(fetch, keys):
    keys = sorted(keys)
    for j in range(0, len(keys), 95):
        group = keys[j : j + 95]
        markets = fetch.read("", tickers=",".join(group), limit=100)["markets"]
        require(
            len(markets) == len(group) and set(group) == {m["ticker"] for m in markets},
            "metadata coverage",
        )
        yield from markets


def stream(fetch, cuts):
    for t in sorted(set(map(int, cuts))):
        rows = page(fetch, t)
        keys = {r["ticker"] for r in rows if r["ticker"].startswith("KXMVE")}
        info = {m["ticker"]: m for m in definitions(fetch, keys)}
        yield t, rows, info


def run():
    d = panel()
    fetch = Cache()
    trades = markets = nba = 0
    for count, (_t, rows, info) in enumerate(stream(fetch, d["cut"]), 1):
        trades += len(rows)
        markets += len(info)
        nba += sum(
            all(v["market_ticker"].startswith("KXNBA") for v in m.get("mve_selected_legs") or [])
            and bool(m.get("mve_selected_legs"))
            for m in info.values()
        )
        if count % 5 == 0 or count in (1, 222):
            row = dict(
                windows=count, trades=trades, markets=markets, nba=nba, requests=len(fetch.hashes)
            )
            print(row, flush=True)
            write(ROOT / "progress.json", row)
    write(
        ROOT / "archive.json",
        dict(
            row,
            plan=checksum(HERE / "plan.md"),
            w42=checksum(HERE.parent / "bridge/players.json"),
            raw=fetch.hashes,
        ),
    )


if __name__ == "__main__":
    run()
