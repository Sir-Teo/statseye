"""Verify December 13 starter calculations without writing a prospective decision."""

import json
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import catalog, models
from research.receipt.project import project as receipt
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.redistribution.pilot import models as versions
from research.stints.live import project_game, setup
from statseye.core import canonical, digest, instant

from .audit import save
from .grade import labels, summarize
from .pilot import identity
from .project import external, project


def run():
    engine = Engine()
    prev = w11.setup(engine)
    trial, _, _ = versions(engine, prev)
    source = json.loads((w11.HERE / "check.json").read_text())
    receipts = models(engine)
    trend = Trend(receipts["trend"])
    batch = []
    with Reader() as db, closing(Decisions(trial)) as src:
        a = setup(engine, db)
        _, model, coef = identity(engine, a)
        view = db.view(engine.scope)
        at = instant("2026-12-14T05:00:00Z")
        games, results = facts(view, at)
        for event, ref in source["games"].items():
            s = games[event]
            tip = instant(s.data["starts_at"])
            old = src.select(event, tip, tip - timedelta(minutes=30))
            later = src.select(event, tip, tip - timedelta(minutes=15))
            entry = receipt(engine, db, old, receipts, trend)
            players = w11.project_game(db, engine, prev, old, entry)
            require(digest(canonical(players)) == ref["hash"], "W11 drift")
            row = dict(old, players=players)
            check, _ = project_game(db, engine, a, row, later)
            news, _ = external(catalog(), "2026-12-13", event, instant(old["cutoff"]))
            predictions = project(a, row, coef, news)
            require(
                all(
                    np.isclose(predictions[p]["p"]["W12"], v["starter"], atol=1e-12, rtol=0)
                    for p, v in check.items()
                ),
                "unexpected starter probability",
            )
            label = results[event]
            batch.append((dict(teams=row["teams"], players=predictions), labels(view, s, label)))
    report = summarize(batch)
    print(report)
    save("check", dict(model=model, replay=report))


if __name__ == "__main__":
    run()
