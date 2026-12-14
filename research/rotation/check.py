"""Read-only replay against four recorded decisions. Never write to the prospective log."""

import json
from contextlib import closing
from time import perf_counter

import numpy as np

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts, sample
from research.race.models import ROOT as RACE
from research.race.project import Engine
from statseye.core import instant

from .pilot import load, project


def run():
    engine = Engine()
    a, model = load()
    asof = instant("2026-12-14T01:45:00Z")
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    with Reader() as db, closing(Decisions(trial)) as store:
        sched, labels = facts(db.view(engine.scope), asof)
        games, _, _ = sample(store, sched, labels, asof, 30)
        require(len(games) == 4, "wrong snapshot")
        for row, *_ in sorted(games, key=lambda game: game[0]["cutoff"]):
            begin = perf_counter()
            lines = project(a, engine, db, row)
            elapsed = perf_counter() - begin
            require(
                lines and len({r["key"] for r in lines}) == len(lines), "duplicate or empty sample"
            )
            require(
                all(0 <= v[k] <= 1 for v in lines for k in ("sports", "corrected", "mid", "D1")),
                "illegal probability",
            )
            require(all(np.isfinite(v["minutes"]) for v in lines), "minutes")
            again = project(a, engine, db, row)
            require(lines == again, "different replays")
            print(row["event"], len(lines), round(elapsed, 3), flush=True)
    print(model)


if __name__ == "__main__":
    run()
