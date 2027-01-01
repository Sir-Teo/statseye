"""W479. Independent arithmetic checks on the frozen Dec 13 local observations."""

import gzip
import hashlib
import json
from collections import Counter

from research.arena.data import checksum, require
from research.execution.depth_check import PIN
from research.next.depth import ROOT, levels, walk
from statseye.core import parse_json
from statseye_lab.depth import PRICE, UNITS, Book


def snapshots():
    path = ROOT / "tape.jsonl"
    require(checksum(path) == PIN, "changed archive")
    for line in path.read_text().splitlines():
        row = parse_json(line)
        if row["kind"] != "depth":
            continue
        require("error" not in row and row["start"] <= row["received"], "bad receipt")
        raw = gzip.decompress((ROOT / "raw" / (row["sha"] + ".gz")).read_bytes())
        require(hashlib.sha256(raw).hexdigest() == row["sha"], "response drift")
        keys = set(row["keys"])
        books = {}
        for item in parse_json(raw)["orderbooks"]:
            k = item["ticker"]
            require(k in keys and k not in books, "unexpected or duplicate ticker")
            books[k] = item["orderbook_fp"]
        yield row, books


def compare():
    counts = Counter()
    events, keys = set(), set()
    for row, books in snapshots():
        counts["responses"] += 1
        counts["missing"] += len(row["keys"]) - len(books)
        keys.update(books)
        events.add(row["event"])
        for data in books.values():
            counts["books"] += 1
            try:
                book = Book.from_bids(data["yes_dollars"], data["no_dollars"])
            except (ValueError, KeyError, TypeError):
                counts["rejected"] += 1
                continue
            counts["two_sided"] += book.two_sided
            for side, ladder in enumerate(levels(data)):
                exact = (book.yes, book.no)[side]
                require([(v.price / PRICE, v.quantity / UNITS) for v in exact] == ladder, "levels")
                counts["levels"] += len(exact)
                counts["fractional"] += sum(v.quantity % UNITS != 0 for v in exact)
                if not exact:
                    continue
                for limit in (exact[0].price, min(PRICE, exact[0].price + 100), PRICE):
                    for size in (1, 10, 100):
                        old = walk(ladder, size, limit / PRICE)
                        new = book.walk(side, size, limit)
                        require(
                            abs(old["quantity"] - new.quantity / UNITS) < 1e-9
                            and old["full"] == new.full
                            and abs(old["mean"] - new.mean) < 1e-10,
                            "sweep disagreement",
                        )
                        counts["checks"] += 1
    return dict(tape=PIN, events=sorted(events), instruments=len(keys), **counts)


if __name__ == "__main__":
    print(json.dumps(compare(), sort_keys=True, indent=2))
