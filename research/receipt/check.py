"""Retrospective feature parity checks. Does not write into the trial ledger."""

import json
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.models import ROOT as RACE
from research.race.project import Engine
from statseye.core import canonical, digest, instant
from statseye.prospective import now

from .project import models, project
from .seed import Trend
from .transport import save


def run():
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    engine = Engine()
    a = models(engine)
    trend = Trend(a["trend"])
    summary = {}
    with Reader() as db, closing(Decisions(trial)) as src:
        games, _ = facts(db.view(engine.scope), now())
        for lead in (90, 30, 15, 5):
            rows = []
            for event, s in sorted(games.items()):
                tip = instant(s.data["starts_at"])
                if not instant("2026-12-13T05:00:00Z") <= tip < instant("2026-12-14T05:00:00Z"):
                    continue
                r = src.select(event, tip, tip - timedelta(minutes=lead))
                if not r:
                    continue
                out = project(engine, db, r, a, trend)
                require(out == project(engine, db, r, a, trend), "nondeterministic")
                rows.append(out)
            require(rows, "no check rows")
            info = [v["report"] for v in rows if v["report"]]
            summary[lead] = dict(
                games=len(rows),
                players=sum(len(r["players"]) for r in rows),
                reports=len(info),
                pdf_errors=[i["pdf_error"] for i in info if i.get("pdf_error")],
                recovered=sum(i["recovered"] for i in info),
                listed=sum(i["listed"] for i in info),
                median_reports=float(np.median([i["count"] for i in info])),
                lag_seconds=float(
                    np.median(
                        [
                            (instant(i["available"]) - instant(i["publication"])).total_seconds()
                            for i in info
                        ]
                    )
                ),
                hash=digest(canonical(rows)),
            )
            print(lead, summary[lead], flush=True)
    save("check", dict(trial=trial, engine=engine.model, summary=summary))


if __name__ == "__main__":
    run()
