"""W301. Reconstruct only completed-possession scores at fixed game clocks."""

import json
from pathlib import Path

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.overtime import durations
from research.possessions import data as pbp
from research.prior.select import catalog
from research.walkforward.longrun import sample

HERE = Path(__file__).parent
ROOT = Path(".data/endgame")
PLAN = "028bb896f136511df590a1a4a88f3dbd94085e154f1bb96a7d6fb83c222c577a"
CLOCKS = (120, 60, 30)


def calendar():
    path = pbp.ROOT / "design.npz"
    pin = json.loads((pbp.HERE / "design.json").read_text())
    require(
        checksum(path) == pin["file"] and checksum(pbp.HERE / "sources.json") == pin["sources"],
        "possession archive drift",
    )
    g = sample()
    with np.load(path) as f:
        for k in ("event", "cut", "home", "away", "ready"):
            np.testing.assert_array_equal(g[k], f[k])
        keep = (g["year"] >= 2022) & np.isfinite(g["ready"])
        valid = f["exact"][keep]
    d = {
        k: g[k][keep] for k in ("event", "cut", "ready", "home", "away", "margin", "total", "year")
    }
    d.update(valid=valid, ot=durations(d))
    require(
        (d["ready"] > d["cut"]).all() and len(set(d["event"])) == len(valid), "invalid schedule"
    )
    return d


def archive(d):
    # Convert M:SS.ss and MM:SS to integer centiseconds before slicing.
    paths = [str(pbp.source(y, False)) for y in pbp.YEARS]
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(paths).create_view("plays")
        rows = db.sql("""
        select game_id,period::int,team_poss,opp,
               (split_part(end_time,':',1)::int*6000+round(100*split_part(end_time,':',2)::double))::int tick,
               pts_poss::int,coalesce(events_seq,'') tags,poss_num_team::int seq
        from plays where period>=4
        order by game_id,period,tick desc,team_poss,seq
        """).fetchall()
    index = {e: i for i, e in enumerate(d["event"])}
    n = len(index)
    names = {v: k for k, v in catalog().teams.items()}
    teams = [(names[h], names[a]) for h, a in zip(d["home"], d["away"], strict=True)]
    max_ot = int(d["ot"].max())
    extra = np.zeros((n, max_ot, 2), int)
    last = np.zeros((n, len(CLOCKS), 2), int)
    seen = np.zeros(n, int)
    lengths = np.zeros(n, int)
    seq = np.zeros((n, 64, 5), np.uint8)
    for event, period, off, opp, tick, pts, tags, _ in rows:
        i = index[event]
        home, away = teams[i]
        require(
            (off, opp) in ((home, away), (away, home))
            and 0 <= tick <= (72000 if period == 4 else 30000)
            and 0 <= pts <= 10,
            "bad record",
        )
        side = int(off == away)
        seen[i] = max(seen[i], period)
        if period > 4:
            extra[i, period - 5, side] += pts
        elif tick <= 12000:
            for j, t in enumerate(CLOCKS):
                last[i, j, side] += pts * (tick <= 100 * t)
            # Approximate shot attribution when the archive combines several actions.
            shots = tags.count("fg")
            made = 0
            if shots and pts >= 2:
                end = tags.split(", ")[-1]
                if end.startswith("fg") or "fta_and1" in tags:
                    made = 3 if pts >= 3 and tags.rfind("fg3") > tags.rfind("fg2") else 2
            require(lengths[i] < 64 and shots < 32, "unbounded tail")
            seq[i, lengths[i]] = (int(tick <= 6000), side, pts, made, shots - int(made > 0))
            lengths[i] += 1
    final = np.column_stack([d["total"] + d["margin"], d["total"] - d["margin"]]) / 2
    require((final == final.astype(int)).all(), "invalid total")
    regulation = final.astype(int) - extra.sum(1)
    tied = regulation[:, 0] == regulation[:, 1]
    ok = (seen == 4 + d["ot"]) & (tied == (d["ot"] > 0)) & (lengths > 0)
    for j in range(max_ot):
        ok &= (d["ot"] <= j + 1) | (extra[:, j, 0] == extra[:, j, 1])
    remaining = regulation[:, None, :] - last
    ok &= (remaining >= 0).all((1, 2))
    keep = d["valid"] & ok
    require((np.diff(last, axis=1) <= 0).all() and (d["margin"] != 0).all(), "invalid sequence")
    return dict(
        d,
        valid=keep,
        lead=remaining[:, :, 0] - remaining[:, :, 1],
        last=last,
        seq=seq,
        lengths=lengths,
        reg=regulation,
    )


def run():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")
    ROOT.mkdir(parents=True, exist_ok=True)
    d = calendar()
    a = archive(d)
    stats = {}
    for year in pbp.YEARS:
        use = d["year"] == year
        keep = use & a["valid"]
        stats[str(year)] = dict(
            games=int(use.sum()),
            exact=int((use & d["valid"]).sum()),
            admitted=int(keep.sum()),
            overtime=int((a["ot"][keep] > 0).sum()),
            max_tail=int(a["lengths"][keep].max()),
            max_points=int(a["last"][keep].sum(2).max()),
        )
    path = ROOT / "sample.npz"
    np.savez_compressed(path, **a)
    print(stats, flush=True)
    write(
        ROOT / "data.json",
        dict(
            plan=PLAN, design=checksum(pbp.HERE / "design.json"), sample=checksum(path), stats=stats
        ),
    )


def load():
    path = ROOT / "sample.npz"
    ref = json.loads((HERE / "data.json").read_text())
    require(
        PLAN == checksum(HERE / "plan.md") == ref["plan"] and checksum(path) == ref["sample"],
        "source drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
