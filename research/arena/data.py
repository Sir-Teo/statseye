"""Export named, hash-pinned decision matrices once. No fitting or preprocessing here."""

import argparse
import csv
import hashlib
import json
import time
from array import array
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import numpy as np

from statseye import Ledger, nba, timeline
from statseye import nba_features as features
from statseye.core import canonical, instant
from statseye.learn import GAME_KEYS, ROLE, STATS
from statseye.state import EventFold, update_rating

HERE = Path(__file__).parent
HORIZON = instant("2026-12-13T05:00:00Z")
LEAD = timedelta(minutes=30)
N = {
    2017: 1230,
    2018: 1230,
    2019: 1230,
    2020: 1059,
    2021: 1080,
    2022: 1230,
    2023: 1230,
    2024: 1230,
    2025: 1230,
    2026: 1230,
    2027: 363,
}
PROTOCOL = "7db4f7d7e0d4ffd11a7498b1225027f8899b2f2e586409429e21a402f4649852"


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(test, message):
    if not test:
        raise ValueError(message)


def files(manifest):
    return {name: sha for sha, name in (line.split() for line in manifest.read_text().splitlines())}


def earlier(folder, path, download=False):
    from urllib.request import urlopen

    pins = files(HERE / "early.sha256")
    folder.mkdir(parents=True, exist_ok=True)
    for name, sha in pins.items():
        table, year = name[:-8].split("-")
        target = folder / name
        if not target.exists() and download:
            kind = "espn" if table == "betting_lines" else "stats"
            url = f"https://basketball-data.billmill.org/nba/{kind}/{table}/season={year}/data.parquet"
            with urlopen(url, timeout=60) as r:
                content = r.read(128 << 20)
            require(hashlib.sha256(content).hexdigest() == sha, f"changed upstream: {name}")
            with target.open("xb") as f:
                f.write(content)
        require(checksum(target) == sha, f"archive mismatch: {name}")
    with Ledger(path) as db, duckdb.connect(config={"threads": 1}) as reader:
        for year in range(2017, 2022):
            games = defaultdict(lambda: {t: [] for t in nba.TABLES})
            for t in nba.TABLES:
                if t == "injury_report" and year < 2019:
                    continue
                for item in nba._records(reader, folder, t, year):
                    games[item["game_id"]][t].append(item)
            require(len(games) == N[year], "incomplete historical schedule")
            db.append(
                (f for g, rows in games.items() for f in nba._game(year, g, rows)),
                provenance={
                    "season": year,
                    "pins": {k: v for k, v in pins.items() if str(year) in k},
                },
            )
        db.verify()


def add_older(state, event):
    features._update(state, event)
    # Use the actual older provider only where consensus was missing.
    data = {(f.kind, f.subject): f.data for f in event.context}
    if data.get(("price_archive", features.CONSENSUS), {}).get("close_spread") is None:
        sbr = data.get(("price_archive", "sbr"), {}).get("close_spread")
        if sbr is not None:
            sides, home = features._game_info(data["schedule", "_"])
            update_rating(state.priced, sides, -sbr, home_bonus=home, rate=0.2)


def make_fold(view, first, state, seed):
    return EventFold(
        view.scope,
        nba.SOURCE,
        state.offseason,
        add_older if first == 2017 else features._update,
        version="sbr-v1" if first == 2017 else features.VERSION,
        context=("schedule", "price_archive"),
        seed_id=seed,
    )


def opportunities(fold, view, end, first):
    events = timeline(view, source=nba.SOURCE, until=end, leads=[LEAD])
    for decision, live, key in fold.decisions(events):
        current = decision.snapshot
        require(
            all(f.kind in {"schedule", "availability"} for f in current.facts),
            "unexpected information in snapshot",
        )
        row = features.frame(decision, live, key, nba.SOURCE, first)
        sched = next(f for f in current.facts if f.kind == "schedule")
        yield row, bool(sched.data["neutral"])


def closing(facts, priority):
    for key in priority:
        if key in facts:
            f = facts[key]
            spread = f.data["close_spread"]
            if spread is not None:
                return -spread, f.available_at.timestamp()
    return np.nan, np.inf


def moneyline(facts):
    if "100" not in facts:
        return np.nan
    data = facts["100"].data
    values = [data["close_home_moneyline"], data["close_away_moneyline"]]
    if any(v is None or abs(v) < 100 for v in values):
        return np.nan
    h, a = [(100 if v > 0 else -v) / (100 + abs(v)) for v in values]
    return h / (h + a)


def build_nba(dbpath, first, last):
    require(dbpath.is_file(), f"missing {dbpath}")
    game = defaultdict(list)
    px, py = array("d"), array("d")
    pg, pids = [], []
    prior, seed = features.State(), ""
    with Ledger(dbpath) as db:
        pin = db.watermark
        for year in range(first, last + 1):
            end = (
                HORIZON
                if year == 2027
                else datetime(year, 9 if first == 2017 else 7, 1, tzinfo=UTC)
            )
            view = db.view(nba.scope(year), mode="historical", watermark=pin)
            results = {f.event_id: f for f in view.at(end, kind="result") if f.source == nba.SOURCE}
            prices = defaultdict(dict)
            for f in view.at(end, kind="price_archive"):
                prices[f.event_id][f.subject] = f
            priority = (features.CONSENSUS, "sbr" if first == 2017 else "100")
            seen = set()
            fold = make_fold(view, first, prior, seed)
            for row, neutral in opportunities(fold, view, end, first):
                g = row["event_id"]
                require(g not in seen, "duplicate contest")
                seen.add(g)
                ix = len(game["event"])
                # Freeze both sets of predictors BEFORE attaching any labels or held-out lines.
                x, roles = features.inputs(row)
                for p, r in roles.items():
                    pg.append(ix)
                    pids.append(p)
                    px.extend(r[k] for k in ROLE)
                h, a = row["home"], row["away"]
                tip = instant(row["starts_at"]).timestamp()
                at = instant(row["cutoff"]).timestamp()
                line, release = closing(prices[g], priority)
                m = results.pop(g, None)
                ready = m.available_at.timestamp() if m else np.inf
                require(at < min(ready, release) and tip - at == 1800, "wrong visibility")
                box = m.data if m else None
                margin = box["teams"][h]["plus_minus"] if box else np.nan
                for p, r in roles.items():
                    if box is None:
                        py.extend([np.nan] * 6)
                        continue
                    player = box["players"].get(p)
                    if (
                        not player
                        or player["team_id"] != (h if r["home"] else a)
                        or player["min"] <= 0
                    ):
                        py.extend([0.0] * 6)
                    else:
                        py.extend(
                            [player[k] for k in STATS[:-1]]
                            + [player["pts"] + player["reb"] + player["ast"]]
                        )
                fields = dict(
                    event=g,
                    year=year,
                    cut=at,
                    home=h,
                    away=a,
                    bonus=0 if neutral else 2,
                    gx=[x[k] for k in GAME_KEYS],
                    news=row["report_at"] is not None,
                    feature=row["feature_id"],
                    margin=margin,
                    ready=ready,
                    spread=line,
                    released=release,
                    close=moneyline(prices[g]),
                    freeze=end.timestamp(),
                )
                for key, val in fields.items():
                    game[key].append(val)
            prior, seed = fold.read(end)
            require(len(seen) == N[year] and not results, f"invalid population {year}")
    return {
        **{k: np.asarray(v) for k, v in game.items()},
        "px": np.frombuffer(px).reshape(-1, len(ROLE)),
        "py": np.frombuffer(py).reshape(-1, len(STATS)),
        "pg": np.asarray(pg),
        "pids": np.asarray(pids),
    }


def build_nfl(path):
    require(
        checksum(path) == files(HERE.parent / "trials.sha256")["nfl.csv"], "NFL checksum mismatch"
    )
    eastern = ZoneInfo("America/New_York")
    with path.open() as f:
        rows = [
            row
            for row in csv.DictReader(f)
            if row["game_type"] == "REG" and 2019 <= int(row["season"]) <= 2025
        ]
    out = defaultdict(list)
    ratings, prices = {}, {}
    year = None
    for r in sorted(rows, key=lambda r: (r["gameday"], r["gametime"], r["game_id"])):
        if int(r["season"]) != year:
            year = int(r["season"])
            ratings = {k: v * 0.5 for k, v in ratings.items()}
            prices = {k: v * 0.5 for k, v in prices.items()}
            history = defaultdict(lambda: deque(maxlen=10))
        tip = (
            datetime.fromisoformat(r["gameday"] + "T" + r["gametime"])
            .replace(tzinfo=eastern)
            .timestamp()
        )
        h, a = ("LV" if r[k] == "OAK" else r[k] for k in ("home_team", "away_team"))
        bonus = 0 if r["location"] == "Neutral" else 2
        base = ratings.get(h, 0) - ratings.get(a, 0) + bonus
        priced = prices.get(h, 0) - prices.get(a, 0) + bonus

        def recent(hist, time):
            gap = min(10, (time - hist[-1][0]) / 86400) if hist else 10
            require(gap > 0.53, "unreleased football result")
            vals = [m for _, m in hist] or [0]
            return np.array([np.mean(vals), np.mean(vals[-3:]), gap, gap <= 1.4, gap <= 5])

        diff = recent(history[h], tip) - recent(history[a], tip)
        margin, spread = int(r["result"]), float(r["spread_line"])
        fields = dict(
            event=r["game_id"],
            year=year,
            cut=tip - 1800,
            home=h,
            away=a,
            bonus=bonus,
            gx=[base, *diff, 0, 0, 0, priced],
            margin=margin,
            ready=tip + 43200,
            spread=spread,
            released=tip + 43200,
            close=np.nan,
            freeze=datetime(year + 1, 3, 1, tzinfo=UTC).timestamp(),
        )
        for key, val in fields.items():
            out[key].append(val)
        update_rating(ratings, (h, a), margin, home_bonus=bonus, rate=0.06)
        update_rating(prices, (h, a), spread, home_bonus=bonus, rate=0.2)
        history[h].append((tip, margin))
        history[a].append((tip, -margin))
    require(len(rows) == 1871, "incomplete NFL data")
    return {k: np.asarray(v) for k, v in out.items()}


def save(folder, tag, data):
    path = folder / f"{tag}.npz"
    np.savez(path, **data)
    digest = checksum(path)
    print(tag, len(data["year"]), digest, flush=True)
    return digest


def load(folder, tag):
    meta = json.loads((folder / "cache.json").read_text())
    path = folder / f"{tag}.npz"
    require(meta["plan"] == PROTOCOL == checksum(HERE / "plan.md"), "protocol mismatch")
    require(checksum(path) == meta[tag], "cache mismatch")
    with np.load(path, allow_pickle=False) as data:
        return {k: data[k] for k in data.files}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true", help="fetch absent older archive files")
    parser.add_argument("--root", type=Path, default=Path(".data"))
    args = parser.parse_args()
    folder = args.root / "arena"
    folder.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    require(checksum(HERE / "plan.md") == PROTOCOL, "modified protocol")
    meta = {"plan": PROTOCOL}
    meta["nba"] = save(folder, "nba", build_nba(args.root / "dec13.sqlite", 2022, 2027))
    meta["nfl"] = save(folder, "nfl", build_nfl(args.root / "nfl.csv"))
    earlier(folder / "earlier", folder / "older.sqlite", args.download)
    meta["older"] = save(folder, "older", build_nba(folder / "older.sqlite", 2017, 2021))
    (folder / "cache.json").write_text(canonical(meta))
    print("seconds", round(time.monotonic() - start, 2))


if __name__ == "__main__":
    main()
