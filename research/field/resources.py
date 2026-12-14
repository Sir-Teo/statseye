"""W334. Pin the individual timeout counts from the immediately preceding row."""

import json

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from . import campus, college, states
from .data import HERE, ROOT, YEARS, source

DESIGN = "8d317b04c755c4c0fa413dc0b85d6e9a182da296d1b7b93ccd90267b9dd230e5"


def augment(db, d, nfl):
    home = np.full(len(d["index"]), -1, int)
    away = home.copy()
    spread = d.get("spread", np.full(len(d["event"]), np.nan)).copy()
    files = json.loads((HERE / ("data.json" if nfl else "campus.json")).read_text())["files"]
    for year in YEARS if nfl else campus.YEARS:
        path = source(year) if nfl else campus.DIR / f"{year}.parquet"
        require(checksum(path) == files[str(year) if nfl else path.name], "changed underlying data")
        ordinal = "file_row_number" if nfl else "game_play_number"
        h = "home_timeouts_remaining" if nfl else '"end.homeTeamTimeouts"'
        a = "away_timeouts_remaining" if nfl else '"end.awayTeamTimeouts"'
        raw = db.execute(
            f"""
        select game_id,{ordinal},lag({h}) over seq,lag({a}) over seq
        from read_parquet(?,file_row_number=true)
        window seq as (partition by game_id order by {ordinal})
        """,
            [str(path)],
        ).fetchall()
        pos = {(key, row): (x, y) for key, row, x, y in raw}
        if not nfl:
            market = db.execute(
                """select game_id, count(distinct homeTeamSpread),bool_and(gameSpreadAvailable), min(homeTeamSpread) from read_parquet(?) group by game_id""",
                [str(path)],
            ).fetchall()
            lines = {k: v for k, n, ok, v in market if ok and n == 1}
            for j in np.flatnonzero(d["year"] == year):
                spread[j] = lines.get(d["event"][j], np.nan)
        row = d["row" if nfl else "ordinal"]
        for j in np.flatnonzero(d["year"][d["index"]] == year):
            x, y = pos[d["event"][d["index"][j]], row[j]]
            require(x in range(4) and y in range(4), "invalid prior timeouts")
            home[j], away[j] = x, y
    np.testing.assert_array_equal(home - away, d["timeouts"])
    return dict(defense=np.where(d["side"] > 0, away, home), line=spread)


def run():
    require(checksum(HERE / "budget.md") == DESIGN, "budget study changed")
    report = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for key in ("nfl", "college"):
            d = states.load() if key == "nfl" else college.load()
            data = augment(db, d, key == "nfl")
            path = ROOT / (key + "_resources.npz")
            np.savez_compressed(path, **data, event=d["event"])
            report[key] = dict(
                file=checksum(path),
                missing=int(np.isnan(data["line"]).sum()),
                test_missing=int((np.isnan(data["line"]) & (d["year"] >= 2024)).sum()),
            )
            print(key, report[key], flush=True)
    write(ROOT / "resources.json", dict(design=DESIGN, results=report))


def attach(d, key):
    path = ROOT / (key + "_resources.npz")
    ref = json.loads((HERE / "resources.json").read_text())
    require(
        checksum(path) == ref["results"][key]["file"] and ref["design"] == DESIGN,
        "changed resources",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(f["event"], d["event"])
        return dict(d, defense=f["defense"], line=f["line"])


if __name__ == "__main__":
    run()
