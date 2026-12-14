"""W388–390. Pinned paired counts from three sports, without current prices."""

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, inputs, mass
from research.combinations.source import write
from research.field import data
from research.field.states import team
from research.intermission import archive, football, model, plays
from research.universal.data import SOCCER, sources, verify
from research.walkforward.clock import monday
from research.workload import calendar

ROOT = Path(".data/conversion")
HERE = Path(__file__).parent
PLAN = "aad90cb54ab0c8a97640402ca05e279e89a6a0d610f8151a170f374c726fe820"
PANELS = ("earlier", "recent", "nfl", "soccer")


def shots(seq):
    result = defaultdict(lambda: [0, 0])
    skips = Counter()
    for v in seq:
        if not v.get("shootingPlay") or v.get("pointsAttempted") != 3:
            continue
        ids = [
            r["athlete"]["id"] for r in v.get("participants", []) if r.get("athlete", {}).get("id")
        ]
        if not ids:
            skips["missing_id"] += 1
            continue
        row = result[ids[0]]
        row[0] += 1
        row[1] += int(bool(v.get("scoringPlay")) and v.get("scoreValue") == 3)
    return result, skips


def basketball():
    d = plays.load()
    index = defaultdict(dict)
    for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True)):
        index[e][p] = i
    pairs = np.full((len(d["event"]), 2), -1)
    audit = Counter()
    for prefix in ("previous_", ""):
        mapping = plays.names(prefix)
        for event, _, body in archive.summaries(prefix):
            if event not in index:
                continue
            ids = {p: k for k, p in plays.athletes(body, mapping).items()}
            end, t = archive.marker(body["plays"])
            tally, skipped = shots(body["plays"][end + 1 :])
            audit.update(skipped)
            for pid, i in index[event].items():
                require(t == d["at"][i] and pairs[i, 0] == -1, "decision mismatch")
                pairs[i] = tally[ids[pid]]
    _, pin = inputs()
    prior = mass(CACHE, pin, "fg3m")[d["index"]]
    x = model.designs(d, "fg3m", prior)["role"]
    for name in PANELS[:2]:
        q, warm, test = calendar.panel(name)
        ix = np.searchsorted(d["index"], q["index"])
        np.testing.assert_array_equal(d["index"][ix], q["index"])
        y = q["y"][:, 4].astype(int)
        a, b = pairs[ix].T
        yield (
            name,
            dict(
                event=q["event"],
                cut=q["at"],
                ready=q["ready"],
                year=q["year"],
                who=q["pid"],
                x=x[ix],
                a=a,
                b=b,
                warm=warm,
                test=test,
                official=y,
                observed=q["fg3m"],
                index=q["index"],
            ),
            dict(
                all_skipped=dict(audit),
                official_conflicts=int(((q["fg3m"] + b != y) & test).sum()),
                source=checksum(plays.HERE / "plays.json"),
            ),
        )


def nfl():
    games = data.schedule()
    d = football.build()
    ids = {k: i for i, k in enumerate(games)}
    tally = np.zeros((len(games), 2, 2, 2), int)
    passed = set()
    refs = json.loads((data.HERE / "data.json").read_text())
    query = """select game_id,posteam,qtr,coalesce(pass_attempt,0),coalesce(complete_pass,0)
        from read_parquet(?, file_row_number=true) order by file_row_number"""
    with duckdb.connect(config={"threads": 1}) as db:
        for year in data.YEARS:
            path = data.source(year)
            require(checksum(path) == refs["files"][str(year)], "NFL source drift")
            for k, pos, q, a, b in db.execute(query, [str(path)]).fetchall():
                if k not in ids:
                    continue
                if q >= 3:
                    passed.add(k)
                if a or b:
                    require(a == 1 and b in (0, 1), "invalid passing play " + k)
                    teams = [team(games[k][key]) for key in ("home", "away")]
                    tally[ids[k], teams.index(pos), int(k in passed)] += [int(a), int(b)]
    first = tally[:, :, 0].reshape(-1, 2)
    a, b = tally[:, :, 1].reshape(-1, 2).T
    np.testing.assert_array_equal(d["first"][:, 1], first[:, 1])
    np.testing.assert_array_equal(d["final"][:, 1], first[:, 1] + b)
    who = np.array([team(row[key]) for row in games.values() for key in ("home", "away")])
    x = np.column_stack((d["context"], first[:, 0], first[:, 0].reshape(-1, 2)[:, ::-1].ravel()))
    warm = d["year"] <= 2019
    return (
        "nfl",
        dict(
            event=d["event"],
            cut=d["cut"],
            ready=d["cut"] + 43200,
            year=d["year"],
            who=who,
            x=x,
            a=a,
            b=b,
            warm=warm,
            test=~warm,
        ),
        dict(source=checksum(data.HERE / "data.json")),
    )


def soccer():
    rows = []
    dropped = []
    for sha, path, league, season in sources():
        verify(path, sha)
        year = 2000 + int(season[-2:])
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                names = [league + "_" + r[k + "Team"] for k in ("Home", "Away")]
                key = "-".join([season, *names])
                require(r["Div"] == league and "�" not in key, "soccer identity")
                tip = int(
                    datetime.strptime(r["Date"] + " " + r["Time"], "%d/%m/%Y %H:%M")
                    .replace(tzinfo=ZoneInfo("Europe/London"))
                    .timestamp()
                )
                try:
                    counts = [(int(r[k + "S"]), int(r[k + "ST"])) for k in ("H", "A")]
                except (ValueError, TypeError, KeyError):
                    counts = []
                if not counts or not all(0 <= b <= a for a, b in counts):
                    dropped.append(key)
                    continue
                for i, (a, b) in enumerate(counts):
                    x = [int(i == 0), *[int(league == s) for s in SOCCER]]
                    rows.append(
                        dict(
                            event=key,
                            cut=tip - 1800,
                            ready=tip + 43200,
                            year=year,
                            who=names[i],
                            opponent=names[1 - i],
                            x=x,
                            a=a,
                            b=b,
                            warm=year <= 2023,
                            test=year > 2023,
                        )
                    )
    return (
        "soccer",
        {k: np.array([r[k] for r in rows]) for k in rows[0]},
        dict(dropped=dropped, source=checksum(HERE.parent / "soccer.sha256")),
    )


def save(name, d, extra):
    a, b = d["a"], d["b"]
    warm, test = d["warm"], d["test"]
    size = 32 if name in PANELS[:2] else 64
    require(((b >= 0) & (b <= a) & (a < size)).all(), "outside paired support")
    require(
        not (warm & test).any() and d["ready"][warm].max() + 172800 <= monday(d["cut"][test]).min(),
        "warm labels",
    )
    require(
        (d["cut"] < d["ready"]).all()
        and len(set(zip(d["event"], d["who"], strict=True))) == len(a),
        "duplicate rows or clock",
    )
    path = ROOT / (name + ".npz")
    np.savez_compressed(path, **d)
    report = dict(
        file=checksum(path),
        size=size,
        warm=int(warm.sum()),
        test=int(test.sum()),
        games=len(set(d["event"][test])),
        weeks=len(set(monday(d["cut"][test]))),
        zeros=int((a[test] == 0).sum()),
        **extra,
    )
    print(name, str(report)[:420], flush=True)
    return report


def load(name):
    ref = json.loads((HERE / "data.json").read_text())
    path = ROOT / (name + ".npz")
    require(
        ref["plan"] == PLAN == checksum(HERE / "plan.md") and checksum(path) == ref[name]["file"],
        "changed inputs",
    )
    with np.load(path, allow_pickle=False) as f:
        return dict(f), ref[name]["size"]


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    require(checksum(HERE / "plan.md") == PLAN, "design changed")
    out = {k: save(k, d, extras) for k, d, extras in basketball()}
    for read in (nfl, soccer):
        k, d, extras = read()
        out[k] = save(k, d, extras)
    write(ROOT / "data.json", dict(plan=PLAN, **out))
