"""Collect and pin all W39 spread bars, verifying earlier small spreads."""

import gzip
import hashlib
import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import ROOT as D2
from research.frontier.archive import Fetch
from research.frontier.gamebook import decode
from research.walkforward.longrun import sample

from .archive import prices
from .meta import HERE, ROOT, SERIES, save, winners


def markets(d):
    sources = json.loads((HERE / "meta.json").read_text())["2027"]["hashes"]
    index = {k.split("-")[1]: i for i, k in enumerate(d["ticker"]) if d["year"][i] == 2027}
    rows = {}
    for key, sha in sources.items():
        b = gzip.decompress((D2 / "raw" / (key + ".gz")).read_bytes())
        require(hashlib.sha256(b).hexdigest() == sha, "metadata drift")
        for r in json.loads(b)["markets"]:
            series, tag = r["event_ticker"].split("-")
            if tag not in index:
                continue
            i = index[tag]
            spec = decode(r, SERIES, tag)
            require(series == SERIES and r["ticker"] not in rows, "duplicate or wrong market")
            opened = datetime.fromisoformat(r["open_time"]).timestamp()
            if not spec or opened > d["cut"][i] + 1200:
                continue
            require(r["status"] == "finalized" and spec[1] > 0, "status")
            rows[r["ticker"]] = dict(
                index=i,
                cut=int(d["cut"][i]),
                level=spec[1] * spec[2],
                opened=opened,
                paid=float(r["settlement_value_dollars"]),
            )
    return rows


def main():
    d = winners()
    rows = markets(d)
    games = sample()
    lookup = dict(zip(games["event"], games["margin"], strict=True))
    fetch = Fetch()
    fetch.folder = ROOT / "ladder"
    fetch.folder.mkdir(exist_ok=True)
    bars = np.empty((len(rows), len(OFFSETS), 5))
    keys = []
    checked = 0
    with np.load(ROOT / "panel2027.npz") as ref:
        old = {
            key: b
            for key, b in zip(
                ref["keys"].flat, ref["spread"].reshape(-1, len(OFFSETS), 5), strict=True
            )
        }
    for j, (key, r) in enumerate(prices(2027, rows, fetch)):
        keys.append(key)
        v = rows[key]
        away = v["level"] < 0
        margin = lookup[d["event"][v["index"]]]
        require(
            np.isfinite(margin)
            and (1 - v["paid"] if away else v["paid"]) == float(margin > v["level"]),
            "unreconciled result " + key,
        )
        if abs(v["level"]) == 1.5:
            require(
                np.array_equal(
                    old[key], matrix(r, key, v["cut"], v["opened"], False), equal_nan=True
                ),
                "small spreads changed " + key,
            )
            checked += 1
        bars[j] = matrix(r, key, v["cut"], v["opened"], away)
    require(len(set(keys)) == len(rows) and checked == 710, "coverage")
    x = {k: np.array([rows[key][k] for key in keys]) for k in ("index", "level", "paid", "opened")}
    order = np.lexsort((x["level"], x["index"]))
    dest = ROOT / "ladder.npz"
    np.savez(
        dest, bars=bars[order], ticker=np.array(keys)[order], **{k: v[order] for k, v in x.items()}
    )
    save("ladder_sources", fetch.hashes)
    report = dict(
        contracts=len(rows),
        checked=checked,
        plan=checksum(HERE / "ladder.md"),
        upstream=checksum(HERE / "archive2027.json"),
        panel=checksum(dest),
        sources=checksum(ROOT / "ladder_sources.json"),
    )
    save("collection", report)
    print(report)


if __name__ == "__main__":
    main()
