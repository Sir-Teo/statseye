"""Check cross-venue coverage on exact questions, without interpreting stale prices as live."""

import json

import numpy as np

from research.arena.data import checksum, require

from .fetch import D1, HERE, ROOT


def check():
    ref = json.loads((HERE.parent / "frontier/results.json").read_text())
    require(
        checksum(D1 / "pinnacle.npz") == ref["evidence"]["pinnacle.npz"]
        and checksum(D1 / "archive.json") == ref["evidence"]["archive.json"]
        and checksum(D1 / "quotes.json") == json.loads((D1 / "archive.json").read_text())["quotes"],
        "sample drift",
    )
    offers = {}
    for event, pid, stat, k, ticker, cut, bid, ask, age in json.loads(
        (D1 / "quotes.json").read_text()
    ):
        key = event, pid, stat, k, cut
        rank = (ask - bid, age, ticker)
        if key not in offers or rank < offers[key][0]:
            offers[key] = (rank, (ask + bid) / 2)
    with np.load(D1 / "pinnacle.npz") as p:
        keys = list(zip(*(p[k] for k in ("event", "pid", "stat", "threshold", "cut")), strict=True))
        pairs = []
        require(len(keys) == len(set(keys)), "more than one book price for a question")
        for i, key in enumerate(keys):
            if key not in offers:
                continue
            (width, age, _), q = offers[key]
            pairs.append((i, width, age, q))
        ids, width, age, q = np.array(pairs).T
        ids = ids.astype(int)
        y, book, seconds, event = (p[k][ids] for k in ("y", "market", "age", "event"))
    coverage = {}
    for kind, mask in [
        ("matched", age < 600),
        ("fresh_cent", (width <= 0.01 + 1e-12) & (age <= 120)),
    ]:
        out = {}
        for max_age in [120, 600, 3600, 21600, 86400]:
            b = mask & (seconds <= max_age)
            row = dict(n=int(b.sum()), games=len(set(event[b])))
            if b.any():
                row["brier"] = {
                    k: float(np.mean((v[b] - y[b]) ** 2))
                    for k, v in dict(midpoint=q, book=book, average=0.5 * (q + book)).items()
                }
            out[str(max_age)] = row
        coverage[kind] = out
    return dict(n=len(keys), coverage=coverage)


if __name__ == "__main__":
    result = check()
    (ROOT / "overlap.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(result)
