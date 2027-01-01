"""W278. Match the audited W12 source and reconstruct regulation changes."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from research.arena.data import checksum, require
from research.combinations.source import write
from research.stints import history
from research.stints.source import YEARS, file
from statseye_lab.substitutions import substitutions

HERE = Path(__file__).parent
ROOT = Path(".data/replacements")
PLAN = "9aa430f0cdcf3dc8f0570a0129babb6c57ea4cfa22a8f9a175289467cd25404b"


def check():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")
    source = HERE.parent / "stints/sources.json"
    audit = HERE.parent / "stints/history.json"
    ref = json.loads(audit.read_text())
    require(checksum(source) == ref["sources"], "archive drift")
    for name, v in json.loads(source.read_text()).items():
        require(checksum(Path(".data/stints") / name) == v["sha"], "stint drift")
    return ref


def extract(db, year, pin):
    boxes = Path(f".data/nba/player_game_logs-{year}.parquet")
    require(checksum(boxes) == pin["boxes"][str(year)], "box drift")
    status = history.read(db, year)
    shifts = defaultdict(list)
    for game, team, p, a, b in db.execute(
        """SELECT game_id,team_id,player_id,in_time,out_time
       FROM read_parquet(?) WHERE game_id LIKE '002%' ORDER BY game_id,team_id,player_id,in_time""",
        [str(file("game_rotations", year))],
    ).fetchall():
        shifts[game, team].append((p, a, b))
    attempts = defaultdict(dict)
    for game, team, p, y in db.execute(
        """SELECT game_id,team_id,player_id,fga
       FROM read_parquet(?) WHERE game_id LIKE '002%' AND min>0""",
        [str(boxes)],
    ).fetchall():
        attempts[game, team][p] = y
    calendar = history.games()
    releases = {
        e: int(t)
        for e, t, y in zip(calendar["event"], calendar["ready"], calendar["year"], strict=True)
        if y == year and t < float("inf")
    }
    rows = []
    counts = Counter()
    for (event, team), (_, _, rot) in sorted(status.items()):
        if event not in releases:
            continue
        if rot is None:
            counts["rejected"] += 1
            continue
        changes = substitutions(shifts[event, team], slots=5, end=2880, breaks=(720, 1440, 2160))
        edges = Counter()
        single = []
        for c in changes:
            if len(c.leaving) == 1:
                single.append((c.leaving[0], c.entering[0]))
            for i, j, v in c.credits():
                edges[i, j] += v
            counts["departures"] += len(c.leaving)
        counts["single"] += len(single)
        counts["batches"] += len(changes)
        counts["accepted"] += 1
        role = {p: [v[5:9].sum(), attempts[event, team].get(p, 0)] for p, v in rot.items()}
        require(abs(sum(v[0] for v in role.values()) - 240) < 1e-6, "regulation budget")
        rows.append(
            dict(
                event=event,
                team=team,
                year=year,
                ready=releases[event],
                role=role,
                links=[[i, j, v] for (i, j), v in sorted(edges.items())],
                single=single,
            )
        )
    prior = pin["audit"][str(year)]
    require(
        counts["rejected"] == prior["no_stints"]
        and len(rows) + counts["rejected"] == prior["teams"],
        "W12 mismatch",
    )
    return rows, dict(counts)


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    pin = check()
    data = []
    audit = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for year in YEARS[1:]:
            rows, v = extract(db, year, pin)
            data.extend(rows)
            audit[str(year)] = v
            print(year, v, flush=True)
    path = ROOT / "rotations.json"
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False))
    write(
        ROOT / "data.json",
        dict(
            plan=PLAN,
            source=checksum(HERE.parent / "stints/history.json"),
            file=checksum(path),
            audit=audit,
        ),
    )


def archive():
    path = ROOT / "rotations.json"
    pin = json.loads((HERE / "data.json").read_text())
    require(
        checksum(path) == pin["file"] and checksum(HERE / "plan.md") == pin["plan"] == PLAN,
        "rotation drift",
    )
    return json.loads(path.read_text())


if __name__ == "__main__":
    run()
