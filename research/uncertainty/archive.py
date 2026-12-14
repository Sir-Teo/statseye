"""W60. Bounded, resumable, public earlier-season candle acquisition."""

import argparse
import fcntl
import gzip
import hashlib
import json
import os
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import HERE as W38
from research.bridge.meta import ROOT as P38
from research.bridge.meta import SERIES, winners
from research.flow.archive import matrix
from research.margins.market import DECISION
from research.prior.archive import Cache
from statseye.core import canonical, digest, stamp
from statseye.prospective import now

from .replay import HERE, ROOT

WINDOW = slice(DECISION - 4, DECISION + 6)


def decode(row, tag):
    strike = row["floor_strike"]
    key = row["ticker"]
    team = key.rsplit("-", 1)[-1][:3]
    require(
        row["market_type"] == "binary"
        and row["strike_type"] == "greater"
        and strike > 0
        and strike % 1 == 0.5
        and team in (tag[-3:], tag[-6:-3])
        and key == f"{SERIES}-{tag}-{team}{int(strike)}"
        and row["event_ticker"] == f"{SERIES}-{tag}"
        and f"more than {strike} points" in row["rules_primary"].lower()
        and row["status"] == "finalized",
        "unexpected contract " + key,
    )
    return strike if team == tag[-3:] else -strike


def population():
    d = winners()
    season = d["year"] == 2026
    idx = {key.split("-")[1]: i for i, key in enumerate(d["ticker"][season])}
    pin = json.loads((HERE / "nba.json").read_text())
    path = ROOT / "nba.npz"
    require(checksum(path) == pin["panel"], "scale panel drift")
    with np.load(path) as f:
        lookup = dict(zip(f["event"], f["y"], strict=True))
    meta = json.loads((W38 / "meta.json").read_text())["2026"]["hashes"]
    rows = []
    for file, sha in meta.items():
        payload = gzip.decompress((P38 / "meta" / (file + ".gz")).read_bytes())
        require(hashlib.sha256(payload).hexdigest() == sha, "metadata drift")
        for r in json.loads(payload)["markets"]:
            tag = r["event_ticker"].split("-", 1)[1]
            if tag not in idx:
                continue
            i = idx[tag]
            level = decode(r, tag)
            opened = datetime.fromisoformat(r["open_time"]).timestamp()
            cut = int(d["cut"][season][i])
            if opened > cut:
                continue
            margin = lookup[d["event"][season][i]]
            cash = float(r["settlement_value_dollars"])
            paid = cash if level > 0 else 1 - cash
            require(paid == float(margin > level), "payout drift")
            rows.append((cut, i, level, r["ticker"], opened, paid))
    require(
        len(idx) == 1229
        and len({(r[1], r[2]) for r in rows}) == len(rows) == len({r[3] for r in rows}),
        "duplicate event or line",
    )
    return sorted(rows)


def old_bars():
    path = P38 / "panel2026.npz"
    require(
        checksum(path) == json.loads((W38 / "archive2026.json").read_text())["panel"], "W38 drift"
    )
    with np.load(path) as f:
        keys, spread = f["keys"], f["spread"]
        return {
            keys[i, j]: spread[i, j, WINDOW].copy()
            for i, j in zip(*np.where(keys != ""), strict=True)
        }


def one(row, old, source):
    t, _, level, key, opened, _ = row
    if abs(level) == 1.5:
        bars = old[key].copy()
        if level < 0:
            bars[:, :2] = bars[:, 1::-1].copy()
            bars[:, 2] = 1 - bars[:, 2]
        return bars
    data = source.get(
        "/" + key + "/candlesticks", start_ts=t - 240, end_ts=t + 300, period_interval=1
    )
    return matrix(data, key, t, opened, level < 0)[WINDOW]


def status(**fields):
    tmp = ROOT / "progress.tmp"
    tmp.write_text(canonical(dict(at=stamp(now()), pid=os.getpid(), **fields)) + "\n")
    tmp.replace(ROOT / "progress.json")


def run(test=False):
    rows = population()
    old = old_bars()
    source = Cache(ROOT / "candles", delay=0.35)
    identity = dict(
        contracts=len(rows),
        games=len(set(r[1] for r in rows)),
        selection=digest(canonical(rows)),
        reuse=sum(abs(r[2]) == 1.5 for r in rows),
        rules=checksum(HERE / "replication.md"),
        collector=checksum(HERE / "archive.py"),
    )
    print(identity, flush=True)
    if test:
        for row in rows[:6]:
            print(row[3], one(row, old, source).shape, flush=True)
        return
    data = np.empty((len(rows), 10, 5))
    for j, row in enumerate(rows):
        if j % 50 == 0:
            status(**identity, completed=j)
        try:
            data[j] = one(row, old, source)
        except Exception as exc:
            status(**identity, completed=j, error=str(exc)[:260], contract=row[3])
            raise
    dest = ROOT / "prior.npz"
    np.savez(
        dest,
        bars=data,
        index=[r[1] for r in rows],
        level=[r[2] for r in rows],
        ticker=[r[3] for r in rows],
        paid=[r[5] for r in rows],
    )
    raw = ROOT / "sources.json"
    raw.write_text(canonical(source.hashes) + "\n")
    final = dict(identity, panel=checksum(dest), raw=checksum(raw))
    (ROOT / "archive.json").write_text(canonical(final) + "\n")
    status(**final, completed=len(rows))
    print(final, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    with (ROOT / "acquisition.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.probe)
