"""Historical integration check. Reconstruct prior issued inputs, never write a live row."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.retention.books import snapshot
from research.stints.live import ASOF
from statseye.core import instant

from .model import HERE, ROOT
from .project import advanced, artifacts, game, hashes, opportunity, players, questions, summarize


def run():
    engine = Engine()
    rec = models(engine)
    trend = Trend(rec["trend"])
    pin = json.loads((HERE / "replay.json").read_text())["settings"]
    reference = json.loads((HERE.parent / "matchups/check.json").read_text())
    trial = json.loads((HERE.parent / "receipt/check.json").read_text())["trial"]
    results = {}
    with Reader() as db, closing(Decisions(trial)) as src:
        a = artifacts(db, engine)
        schedules, _ = facts(db.view(engine.scope), ASOF)
        for event, ref in reference["games"].items():
            tip = instant(schedules[event].data["starts_at"])
            early, late = [src.select(event, tip, tip - timedelta(minutes=i)) for i in (30, 15)]
            require(early and late, "missing archived snapshot")
            roster = opportunity(db, engine, early)
            w24, h = advanced(db, engine, a, early, project(engine, db, early, rec, trend))
            require(ref["hash"] == h, "W19 drift")
            for k in roster:
                roster[k]["W24"] = w24[k]
            estimates = early["estimates"]["independent"]
            # Deliberately synthetic price inputs exercise orientation and allocation.
            quotes = [
                ("winner", 0.0, 1, 0.55, 0.01),
                ("total", 222.5, 1, 0.47, 0.01),
                ("margin", 4.5, -1, 0.32, 0.01),
            ]
            laws = summarize(game(pin, estimates, quotes))
            parent = dict(
                roster=roster, teams=early["teams"], estimates=estimates, quotes=quotes, laws=laws
            )
            panel = players(pin, parent, project(engine, db, late, rec, trend)["players"])
            lines = snapshot(db, event, tip - timedelta(minutes=14), db.watermark)["lines"]
            out = questions(panel, lines)
            results[event] = dict(
                w19=h,
                n=len(roster),
                lines=len(out["lines"]),
                forecast=hashes(panel),
                questions=hashes(out),
            )
    write(
        ROOT / "check.json",
        dict(
            plan=checksum(HERE / "pilot.md"), replay=checksum(HERE / "replay.json"), games=results
        ),
    )
    print(
        len(results),
        sum(v["n"] for v in results.values()),
        sum(v["lines"] for v in results.values()),
    )


if __name__ == "__main__":
    run()
