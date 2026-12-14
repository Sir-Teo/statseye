"""Public historical exchange metadata and candles. Files stay in the ignored cache."""

import gzip
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from research.arena.data import require
from statseye.exchange import BASE, SERIES

ROOT = Path(".data/prior")
HERE = Path(__file__).parent
ARCHIVE = BASE.replace("/markets", "/historical/markets")


class Cache:
    def __init__(self, folder, delay=0.35):
        self.folder = folder
        self.folder.mkdir(exist_ok=True, parents=True)
        self.last = 0
        self.delay = delay
        self.hashes = {}

    def get(self, path="", **params):
        url = ARCHIVE + path + "?" + urlencode(params)
        key = hashlib.sha256(url.encode()).hexdigest()
        dest = self.folder / (key + ".gz")
        if dest.exists():
            body = gzip.decompress(dest.read_bytes())
        else:
            require(os.environ.get("STATSEYE_OFFLINE") != "1", "missing archive " + key)
            for attempt in range(6):
                time.sleep(max(0, self.last + self.delay - time.monotonic()))
                self.last = time.monotonic()
                try:
                    with urlopen(url, timeout=25) as r:
                        body = r.read(16 << 20)
                    json.loads(body)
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


def markets(cache):
    for series in SERIES:
        cursor = ""
        seen = set()
        for page in range(200):
            data = cache.get(
                series_ticker=series, limit=1000, **({"cursor": cursor} if cursor else {})
            )
            group = data["markets"]
            if page % 10 == 0 and group:
                print(series, page, group[-1]["ticker"], flush=True)
            for r in group:
                require(r["event_ticker"].startswith(series + "-"), "wrong series")
                yield r
            cursor = data.get("cursor")
            if not cursor:
                break
            require(cursor not in seen, "pagination loop")
            seen.add(cursor)
        else:
            raise ValueError("pagination limit")


if __name__ == "__main__":
    cache = Cache(ROOT / "metadata")
    print(sum(1 for _ in markets(cache)))
    (ROOT / "metadata.json").write_text(json.dumps(cache.hashes, sort_keys=True, indent=2) + "\n")
