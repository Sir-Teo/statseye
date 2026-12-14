"""Cache public trade pages for the preregistered W15 tight game panel."""

import argparse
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
from research.impact.movement import panel
from research.tight.analysis import fresh_cent

HERE = Path(__file__).parent
ROOT = Path(".data/passive")
API = "https://external-api.kalshi.com/trade-api/v2/"


def save(name, obj):
    (ROOT / (name + ".json")).write_text(
        json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


class Cache:
    def __init__(self, download=False):
        self.folder = ROOT / "tape"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.download = download
        self.after = 0
        self.hashes = {}

    def get(self, path, **params):
        url = API + path + ("?" + urlencode(params) if params else "")
        key = hashlib.sha256(url.encode()).hexdigest()
        dest = self.folder / (key + ".gz")
        if dest.exists():
            body = gzip.decompress(dest.read_bytes())
        else:
            require(self.download and os.getenv("STATSEYE_OFFLINE") != "1", "uncached " + key)
            for attempt in range(6):
                time.sleep(max(0, self.after - time.monotonic()))
                self.after = time.monotonic() + 0.23
                try:
                    with urlopen(url, timeout=25) as response:
                        body = response.read(4 << 20)
                    obj = json.loads(body)
                    require("trades" in obj or "trades_created_ts" in obj, "unexpected response")
                    break
                except (OSError, ValueError) as exc:
                    if attempt == 5 or (
                        isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429
                    ):
                        raise
                    time.sleep(2 ** (attempt + 1))
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(body, compresslevel=2, mtime=0))
            tmp.replace(dest)
        self.hashes[key] = hashlib.sha256(body).hexdigest()
        return json.loads(body)


def trades(cache, ticker, cut, boundary):
    require(cut + 1500 < boundary or cut >= boundary, "window straddles API cutoff")
    endpoint = "historical/trades" if cut < boundary else "markets/trades"
    cursor = ""
    seen = set()
    for _ in range(50):
        page = cache.get(
            endpoint,
            ticker=ticker,
            min_ts=cut,
            max_ts=cut + 1500,
            limit=1000,
            **({"cursor": cursor} if cursor else {}),
        )
        yield from page["trades"]
        cursor = page.get("cursor")
        if not cursor:
            return
        require(cursor not in seen, "cursor loop")
        seen.add(cursor)
    raise ValueError("unfinished pagination")


def selected():
    d, use, news, *_ = panel()
    tight = use & fresh_cent(*d["lead"][:, 2, 1:].T)
    idx = np.r_[np.flatnonzero(tight & news), np.flatnonzero(tight & ~news)]
    require(len(idx) == 1393 and news[idx].sum() == 420, "W15 selection changed")
    return d, idx, news


def run(download):
    cache = Cache(download)
    boundary = datetime.fromisoformat(
        cache.get("historical/cutoff")["trades_created_ts"]
    ).timestamp()
    d, idx, _ = selected()
    total = 0
    for j, i in enumerate(idx, 1):
        total += sum(1 for _ in trades(cache, str(d["ticker"][i]), int(d["cut"][i]), boundary))
        if j % 25 == 0 or j == len(idx):
            print(j, len(cache.hashes), total, flush=True)
    save("sources", cache.hashes)
    save(
        "archive",
        dict(
            plan=checksum(HERE / "plan.md"),
            sources=checksum(ROOT / "sources.json"),
            boundary=boundary,
            games=len(idx),
            pages=len(cache.hashes) - 1,
            records=total,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    run(parser.parse_args().download)
