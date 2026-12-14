"""W245. Match total lines to the pinned NFL schedule by date and teams."""

import csv
from collections import Counter
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.bridge.archive import prices
from research.combinations.source import write
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import Fetch
from statseye.nba_feeds import ET

from .archive import HERE, ROOT

CSV = ROOT.parent / "nfl.csv"


def schedule():
    pin = next(
        r.split()[0]
        for r in (HERE.parent / "trials.sha256").read_text().splitlines()
        if r.endswith("  nfl.csv")
    )
    require(checksum(CSV) == pin, "nflverse drift")
    games = {}
    with CSV.open() as stream:
        for row in csv.DictReader(stream):
            if not "2026-10-20" <= row["gameday"] <= "2026-12-10":
                continue
            at = datetime.strptime(
                row["gameday"] + " " + row["gametime"], "%Y-%m-%d %H:%M"
            ).replace(tzinfo=ET)
            teams = "".join(
                {"LA": "LAR", "JAX": "JAC"}.get(row[k], row[k]) for k in ("away_team", "home_team")
            )
            tag = f"{at:%y%b%d}{teams}".upper()
            require(
                tag not in games
                and int(row["total"]) == int(row["home_score"]) + int(row["away_score"]),
                "NFL schedule",
            )
            games[tag] = (row["game_id"], int(at.timestamp()) - 1800, int(row["total"]))
    return games


def metadata(fetch, games, series):
    rows = {}
    cursor = ""
    extra = set()
    for _ in range(50):
        page = fetch.get(
            series_ticker=series,
            limit=1000,
            min_close_ts=1792454400,
            max_close_ts=1797138000,
            **({"cursor": cursor} if cursor else {}),
        )
        for r in page["markets"]:
            prefix, tag = r["event_ticker"].split("-")
            key = r["ticker"]
            require(prefix == series and key.startswith(r["event_ticker"] + "-"), "wrong series")
            if tag not in games:
                extra.add(tag)
                continue
            event, t, y = games[tag]
            level = float(r["floor_strike"])
            require(
                key not in rows
                and r["strike_type"] == "greater"
                and level % 1 == 0.5
                and r["status"] == "finalized"
                and float(r["settlement_value_dollars"]) == int(y > level),
                series + " payout or strike " + key,
            )
            rows[key] = dict(
                event=event,
                cut=t,
                level=level,
                paid=int(y > level),
                opened=int(datetime.fromisoformat(r["open_time"]).timestamp()),
            )
        cursor = page["cursor"]
        if not cursor:
            break
    require(not cursor, "unfinished pagination")
    missing = sorted(k for k, v in games.items() if v[0] not in {r["event"] for r in rows.values()})
    print("unmapped", missing, sorted(extra), flush=True)
    require(not missing, "unmapped games " + series)
    return rows, sorted(extra)


def collect(fetch, name, games, series, plan, **pins):
    rows, extra = metadata(fetch, games, series)
    events = sorted({v["event"] for v in rows.values()})
    counts = Counter(v["event"] for v in rows.values())
    n, m = len(events), max(counts.values())
    levels = np.full((n, m), np.nan)
    bars = np.full((n, m, len(OFFSETS), 5), np.nan)
    bars[..., 4] = 0
    cut = np.zeros(n, int)
    paid = np.full_like(levels, np.nan)
    keys = np.full((n, m), "", dtype="<U64")
    pos = {}
    for i, e in enumerate(events):
        names = sorted(
            (k for k, v in rows.items() if v["event"] == e), key=lambda k: rows[k]["level"]
        )
        for j, k in enumerate(names):
            v = rows[k]
            levels[i, j], paid[i, j], cut[i], keys[i, j] = v["level"], v["paid"], v["cut"], k
            require(len(k) <= 64 and (not j or levels[i, j] > levels[i, j - 1]), "strike order")
            pos[k] = (i, j)
    for k, r in prices(2027, rows, fetch):
        i, j = pos.pop(k)
        bars[i, j] = matrix(r, k, int(cut[i]), rows[k]["opened"], False)
    require(not pos, "missing bars")
    path = ROOT / f"{name}.npz"
    np.savez_compressed(
        path, event=np.array(events), level=levels, cut=cut, paid=paid, ticker=keys, bars=bars
    )
    write(ROOT / f"{name}_sources.json", fetch.hashes)
    result = dict(
        plan=checksum(HERE / plan),
        panel=checksum(path),
        **pins,
        sources=checksum(ROOT / f"{name}_sources.json"),
        games=n,
        contracts=len(rows),
        extra=extra,
        counts={str(k): v for k, v in Counter(counts.values()).items()},
    )
    write(ROOT / f"{name}.json", result)
    print(result, flush=True)


def run():
    fetch = Fetch()
    fetch.folder = ROOT / "football"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    collect(fetch, "football", schedule(), "KXNFLTOTAL", "totals.md", csv=checksum(CSV))


if __name__ == "__main__":
    run()
