"""Exercise past handoffs entirely in memory. These cases never enter live storage."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.matchups import pilot as w19
from research.possessions.live import forecast
from research.price_trial.export import FILE
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.redistribution.pilot import offers
from research.stints.live import ASOF
from statseye.core import canonical, digest, instant

from .project import offers as recorded
from .project import parameters, score, summarize
from .project import project as predict
from .replay import HERE, ROOT


def run():
    pin = parameters()
    grades = []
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
        _, labels = facts(db.view(engine.scope), instant("2026-12-14T08:00:00Z"))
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
            deadline = tip - timedelta(minutes=14)
            sources, lines = recorded(db, event, deadline, db.watermark)
            forecasts = predict(pin, out, lines)
            altered = [
                dict(v, mid=0.44, width=0.02, age=1.0) if v["stat"] == "pra" else v for v in lines
            ]
            masked = [v for v in lines if v["stat"] != "pra"]
            require(
                forecasts == predict(pin, out, altered) == predict(pin, out, masked),
                "held-out information leaked",
            )
            trial = dict(players=forecasts, lines=lines, teams=row["teams"])
            result = score(trial, pin, labels[event].data["players"])
            grades.append(result)
            games[event] = dict(
                books=len(sources),
                lines=len(lines),
                pra=len(lines) - len(masked),
                candidates=len(out),
                inputs=digest(canonical([sources, lines])),
                forecast=digest(canonical(forecasts)),
                score=digest(canonical(result)),
            )
    summary = summarize(grades)
    require(
        summary["tight"] and summary["scores"]["missing"]["n"] and summary["scores"]["quoted"]["n"],
        "insufficient integration cases",
    )
    report = dict(
        games=games,
        parent=w19.identity(a),
        export=checksum(FILE),
        plan=checksum(HERE / "pilot.md"),
        appearances=summary["appearances"],
        tight=summary["tight"],
        withdrawn=summary["withdrawn"],
        sizes={k: v["n"] for k, v in summary["scores"].items()},
    )
    write(ROOT / "check.json", report)
    print(report["sizes"], report["tight"])


if __name__ == "__main__":
    run()
