"""Exercise past handoffs entirely in memory. These cases never enter live storage."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.matchups import pilot as w19
from research.possessions.live import forecast
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.redistribution.pilot import offers
from research.stints.live import ASOF
from statseye.core import canonical, digest, instant

from .export import FILE, ROOT
from .project import load, receipts, targets
from .project import project as compute


def run():
    pin = load()
    engine = Engine()
    model = w11.setup(engine)
    rec = models(engine)
    trend = Trend(rec["trend"])
    reference = json.loads((w19.HERE / "check.json").read_text())
    early = json.loads((w11.HERE / "check.json").read_text())
    games = {}
    with Reader() as db, closing(Decisions(early["trial"])) as src:
        a = w19.setup(db, engine)
        schedules, _ = facts(db.view(engine.scope), ASOF)
        for event, ref in reference["games"].items():
            tip = instant(schedules[event].data["starts_at"])
            deadline = tip - w19.LEAD
            row = src.select(event, tip, deadline)
            entry = project(engine, db, row, rec, trend)
            players = w11.project_game(db, engine, model, row, entry)
            require(digest(canonical(players)) == early["games"][event]["hash"], "W11 drift")
            parent = dict(row, players=players, lines=offers(db, engine, row, deadline))
            base = forecast(db, engine, a, row, parent)
            out = w19.forecast(db, engine, a, row, parent, dict(players=base))
            require(digest(canonical(out)) == ref["hash"], "W19 drift")
            item = dict(players=out, cutoff=row["cutoff"])
            preds = compute(pin, parent, item, deadline)
            require(preds == compute(pin, parent, item, deadline), "unstable inference")
            books = receipts(db, engine.scope, event, deadline + timedelta(minutes=5), ASOF)
            actual = targets(preds, books)
            games[event] = dict(
                n=len(actual),
                observed=sum(r["target"] is not None for r in actual),
                predictions=digest(canonical(preds)),
                labels=digest(canonical(actual)),
            )
    require(sum(v["observed"] for v in games.values()) > 0, "no historical pair")
    report = dict(games=games, export=checksum(FILE), parent=w19.identity(a))
    write(ROOT / "check.json", report)
    print(report)


if __name__ == "__main__":
    run()
