"""Preselect strikes without looking at market outcomes, prices or volumes."""

import json
import os
import re
from collections import Counter
from datetime import datetime
from urllib.request import urlopen

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.dynamic.state import ROOT as W2
from research.frontier.counts import get
from research.walkforward.longrun import sample
from statseye.exchange import SERIES
from statseye.learn import STATS
from statseye.nba_feeds import ET, norm

from .archive import HERE, ROOT, Cache, markets

PINS = {
    "player_seasons": "5f3833754823f1c79a77c7896bea84918d32d994ba38a54c521979ef49694bdf",
    "team_seasons": "b51902fe7c68d5459c6531a8471afc8a7faee795677ff90cc530a32803bfaee7",
}


class Mapping:
    def __init__(self):
        with duckdb.connect(config={"threads": 1}) as db:
            self.teams = dict(
                db.execute(
                    "select nba_abbrev,team_id from read_parquet(?) where is_nba",
                    [str(ROOT / "team_seasons-2026.parquet")],
                ).fetchall()
            )
            self.players = {}
            for name, pid in db.execute(
                "select name,player_id from read_parquet(?) where name is not null",
                [str(ROOT / "player_seasons-2026.parquet")],
            ).fetchall():
                self.players.setdefault(norm(name), set()).add(pid)

    def player(self, name):
        match = self.players.get(norm(name), set())
        return next(iter(match)) if len(match) == 1 else None


def catalog():
    for name, sha in PINS.items():
        f = ROOT / (name + "-2026.parquet")
        if not f.exists() and os.environ.get("STATSEYE_OFFLINE") != "1":
            with urlopen(
                f"https://basketball-data.billmill.org/nba/stats/{name}/season=2026/data.parquet",
                timeout=30,
            ) as r:
                f.write_bytes(r.read(8 << 20))
        require(checksum(f) == sha, "changed team or player mapping")
    return Mapping()


def parse(row, clubs):
    ticker = row["ticker"]
    series, tag = row["event_ticker"].split("-", 1)
    name = re.fullmatch(r"(.+): ([1-9][0-9]*)\+", row["yes_sub_title"])
    if not name or not ticker.startswith(row["event_ticker"] + "-"):
        return None
    code = ticker[len(row["event_ticker"]) + 1 :][:3]
    k = int(name[2])
    if (
        row["market_type"] != "binary"
        or row["strike_type"] not in ("greater", "structured")
        or row.get("floor_strike") != k - 0.5
        or not ticker.endswith("-" + name[2])
        or code not in (tag[-6:-3], tag[-3:])
        or code not in clubs.teams
    ):
        return None
    return tag, clubs.teams[code], clubs.player(name[1]), SERIES[series], k


def run():
    clubs = catalog()
    codes = {v: k for k, v in clubs.teams.items()}
    a = sample()
    pins = json.loads((W2 / "players.json").read_text())
    require(checksum(W2 / "means.npz") == pins["means"], "mean drift")
    name = pins["inner"]["2026"]["chosen"]
    with np.load(W2 / "means.npz") as saved:
        means = saved[name]
    sched = {}
    for i in np.flatnonzero(a["year"] == 2026):
        day = datetime.fromtimestamp(a["cut"][i] + 1800, ET)
        tag = f"{day:%y%b%d}{codes[a['away'][i]]}{codes[a['home'][i]]}".upper()
        require(tag not in sched, "ambiguous game")
        sched[tag] = i
    require(len(sched) == 1230, "schedule incomplete")
    g = a["pg"]
    team = np.where(get(a["px"], "home"), a["home"][g], a["away"][g])
    player = {(g[i], team[i], a["pids"][i]): i for i in np.flatnonzero(a["year"][g] == 2026)}
    choices = {}
    counts = Counter()
    cache = Cache(ROOT / "metadata")
    for r in markets(cache):
        if r["event_ticker"].split("-", 1)[1] not in sched:
            counts["outside"] += 1
            continue
        info = parse(r, clubs)
        if not info:
            counts["unsupported"] += 1
            continue
        tag, club, pid, stat, k = info
        j = sched[tag]
        cut = int(a["cut"][j])
        if datetime.fromisoformat(r["open_time"]).timestamp() > cut:
            counts["late"] += 1
            continue
        i = player.get((j, club, pid))
        if i is None:
            counts["missing_profile" if pid else "unresolved"] += 1
            continue
        counts["eligible"] += 1
        key = (str(a["event"][j]), pid, stat)
        strike = (abs(float(means[i, STATS.index(stat)]) - (k - 0.5)), r["ticker"])
        row = dict(
            event=key[0], pid=pid, stat=stat, threshold=k, ticker=r["ticker"], cut=cut, index=int(i)
        )
        if key not in choices or strike < choices[key][0]:
            choices[key] = (strike, row)
    require(json.loads((ROOT / "metadata.json").read_text()) == cache.hashes, "metadata drift")
    rows = sorted([r for _, r in choices.values()], key=lambda row: (row["cut"], row["ticker"]))
    # Interleave dates deterministically so incomplete retrieval can measure coverage across months.
    order = np.random.default_rng(20261213).permutation(len(rows))
    rows = [rows[i] for i in order]
    (ROOT / "selected.json").write_text(json.dumps(rows, sort_keys=True))
    result = dict(
        plan=checksum(HERE / "plan.md"),
        metadata=checksum(ROOT / "metadata.json"),
        strikes=checksum(ROOT / "selected.json"),
        model=name,
        counts=counts,
        selected=len(rows),
        games=len({r["event"] for r in rows}),
        by_stat=Counter(r["stat"] for r in rows),
    )
    print(result)
    (ROOT / "selection.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    run()
