"""W277. First application of the frozen designs to later snap counts."""

import csv
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from research.allocation import nfl, snap_models
from research.allocation.minutes import reconcile, total
from research.arena.data import checksum, require
from research.combinations.source import write
from research.memory.snaps import signals

from .data import HERE, ROOT
from .nfl import TRANSFER, compare, competition, history, positions

PIN = "465ffc2865e3a79309426a6f4a43de7b7d62f4373fc082acbed6fa9ee4fe1b27"
PLAN = "fdc913771896bda1b4495813115586a9bd32edda57e53c6f01f18d39e9118bd3"


def later(pos):
    file = ROOT / "snap_counts_2026.csv"
    require(checksum(file) == PIN, "later snapshot changed")
    with (ROOT.parent / "nfl.csv").open() as f:
        schedule = {
            r["game_id"]: r
            for r in csv.DictReader(f)
            if r["season"] == "2026" and r["game_type"] == "REG" and r["gameday"] <= "2026-12-07"
        }
    groups = defaultdict(dict)
    with file.open() as f:
        for r in csv.DictReader(f):
            game, team, p = r["game_id"], r["team"], r["pfr_player_id"]
            if game not in schedule:
                continue
            s = schedule[game]
            require(
                r["season"] == "2026"
                and r["game_type"] == "REG"
                and p not in ("", "NA")
                and p not in groups[game, team]
                and {team, r["opponent"]} == {s["home_team"], s["away_team"]},
                "invalid row",
            )
            groups[game, team][p] = tuple(int(r[u + "_snaps"]) for u in nfl.UNITS)
            pos[game, team, p] = r["position"]
    require(len(groups) == 2 * len(schedule) > 0, "incomplete schedule coverage")
    for (game, team), snaps in sorted(groups.items()):
        s = schedule[game]
        time = datetime.fromisoformat(s["gameday"] + "T" + s["gametime"]).replace(
            tzinfo=ZoneInfo("America/New_York")
        )
        yield (int(time.timestamp()), 2026, game, team, snaps)


def estimate(d, ref, z):
    x = np.column_stack([snap_models.design(d), z])
    use = d["year"] == 2026
    p, m = snap_models.season(d, x, d["y"], 2026)[:, :2].T
    group = d["c"][use]
    c = group - group.min()
    target = total(c, ref["proportional"][use])
    cap = 100 * total(c, p * (m > 0))
    out = np.zeros(len(x))
    out[use] = p * reconcile(c, p, m, m, np.minimum(target, cap), cap=100.0)
    return out


def run():
    require(
        checksum(HERE / "transfer.md") == TRANSFER and checksum(HERE / "extension.md") == PLAN,
        "protocol drift",
    )
    records = nfl.load()
    pos = positions()
    new = list(later(pos))
    records.extend(new)
    results = {}
    for u, name in enumerate(nfl.UNITS):
        for lag in (48, 96):
            key = name + str(lag)
            d = nfl.panel(records, u, lag)
            role = history(d, records, pos, u, lag)
            own, x = competition(d, role)
            base = np.split(signals(d), 2, axis=1)[0]
            ref, _ = nfl.predict(d)
            pred = {
                k: estimate(d, ref, z)
                for k, z in dict(
                    W214=base,
                    position=np.column_stack((base, own)),
                    peers=np.column_stack((base, own, x)),
                ).items()
            }
            r = compare(d, pred, [2026])
            results[key] = r
            print(key, r["means"], r["passed"], flush=True)
    write(
        ROOT / "extension.json",
        dict(
            plan=PLAN,
            design=TRANSFER,
            source=PIN,
            games=len(new) // 2,
            schedule=checksum(ROOT.parent / "nfl.csv"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
