"""Isolated noncommercial historical evaluation. Never import sample lines in fitting."""

import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.edge.news import home_prices
from statseye.nba_feeds import ET, Catalog, norm

from .depth import ROOT

BASE = "https://huggingface.co/datasets/theoddsgap/us-sports-betting-odds-sample-week/resolve/d5bc170b7c8188e99db2f9e8e775f6eb78cfc73f/"
HASHES = {
    "game_lines-part-001": "4aa39d4c7927b7dc445edd63f4f216cb52045b722026aa915bb7a1868a7daaaf",
    "game_lines-part-002": "bdc6e3de329c0bb6901b871ead8d4d9f670a0a9980d9a13d531dd6cafeaa2745",
    "game_summary": "0d4f77a683c84d46d3b005c7b5ed05fba6bc6fa1956c0700bb826092cc9a61fd",
}
EXCLUDED = {"kalshi", "novig", "prophetx", "polymarket_us"}


def fetch():
    for name, h in HASHES.items():
        p = ROOT / "history" / (name + ".parquet")
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            require(os.getenv("STATSEYE_OFFLINE") != "1", "missing offline sample")
            with urlopen(BASE + p.name, timeout=25) as r:
                tmp = p.with_suffix(".tmp")
                tmp.write_bytes(r.read(10 << 20))
            require(checksum(tmp) == h, "sample changed")
            tmp.replace(p)
        require(checksum(p) == h, "sample drift")


def probability(a):
    require(abs(a) >= 100, "bad odds")
    return 100 / (100 + a) if a > 0 else -a / (100 - a)


def paired(home, away):
    x, y = probability(home), probability(away)
    return x / (x + y)


def panel():
    fetch()
    root = ROOT / "history"
    with duckdb.connect(config={"threads": 2}) as db:
        labels = db.execute(
            "SELECT game_id,home,away,game_date,result FROM read_parquet(?) WHERE league='nba' AND market='ml' AND side='home'",
            [str(root / "game_summary.parquet")],
        ).fetchall()
        rows = db.execute(
            """select game_id,epoch(snapshot_ts::timestamptz),book, max(american_odds) filter(where side='home'),max(american_odds) filter(where side='away')
          from read_parquet(?) where sport='basketball_nba' and market='ml'
          group by 1,2,3 having count(*)=2 and count(distinct side)=2 order by 1,2,3""",
            [str(root / "game_lines-part-00[12].parquet")],
        ).fetchall()
    catalog = Catalog(Path(".data/nba"), 2027)
    books = home_prices()
    by_id = {}
    with np.load(".data/arena/nba.npz") as d:
        labels_nba = dict(zip(d["event"], d["margin"], strict=True))
    for game, home, away, day, result in labels:

        def club(name):
            code = catalog.names.get(
                norm("LA Clippers" if name == "Los Angeles Clippers" else name)
            )
            return catalog.teams.get(code)

        event = catalog.games.get((str(day), club(home), club(away)))
        if event not in books or result not in ("win", "loss"):
            continue
        tip, bars = books[event]
        require(
            str(datetime.fromtimestamp(tip, ET).date()) == str(day)
            and (labels_nba[event] > 0) == (result == "win"),
            "schedule or result mismatch",
        )
        by_id[game] = event
    require(len(set(by_id.values())) == len(by_id), "ambiguous game")
    tape = defaultdict(lambda: defaultdict(dict))
    providers = set()
    for game, ts, k, h, a in rows:
        if game not in by_id or k in EXCLUDED or not h or not a or min(abs(h), abs(a)) < 100:
            continue
        e = by_id[game]
        tip = books[e][0]
        if ts >= tip:
            continue
        providers.add(k)
        tape[e][ts][k] = paired(h, a)
    return (
        tape,
        books,
        labels_nba,
        dict(
            summary=len(labels),
            matched=len(by_id),
            providers=sorted(providers),
            pregame_pairs=sum(len(v) for rows in tape.values() for v in rows.values()),
        ),
    )


def consensus(tape, deadline, age):
    times = [ts for ts in tape if 0 <= deadline - ts <= age]
    if times:
        # Never keep a withdrawn price by searching back for a more complete panel.
        values = list(tape[max(times)].values())
        if len(values) >= 3:
            return float(np.median(values))
    return None


def exchange(bars, i, age=120):
    r = bars.get(str(i))
    if r and r[2] <= age and r[1] - r[0] <= 0.05 + 1e-9:
        return (r[0] + r[1]) / 2


def score(v):
    if not v:
        return dict(n=0)
    x, y, z = np.array(v).T
    return dict(
        n=len(z),
        exchange=float(np.mean((x - z) ** 2)),
        consensus=float(np.mean((y - z) ** 2)),
        blend=float(np.mean(((x + y) / 2 - z) ** 2)),
    )


def run():
    tape, books, labels, summary = panel()
    out = dict(source=summary, by_age={})
    for age in [120, 900, 3600]:
        by_lead = {}
        for lead in [90, 30, 5]:
            v = []
            for e, t in tape.items():
                tip, bars = books[e]
                q = exchange(bars, -lead)
                y = consensus(t, tip - 60 * lead, age)
                if q is not None and y is not None:
                    v.append([q, y, int(labels[e] > 0)])
            by_lead[str(lead)] = score(v)
        out["by_age"][str(age)] = by_lead
    moves = []
    games = set()
    for e, t in tape.items():
        tip, bars = books[e]
        for ts in sorted(t):
            i = int((ts - tip) // 60)
            if not -120 <= i <= -6:
                continue
            q = exchange(bars, i, 60)
            z = exchange(bars, i + 6, 60)
            other = consensus(t, ts, 0)
            if None not in (q, z, other):
                games.add(e)
                moves.append((q, other, z))
    out["five_minute_price"] = dict(games=len(games), **score(moves))
    return out


if __name__ == "__main__":
    result = run()
    (ROOT / "historical.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(result)
