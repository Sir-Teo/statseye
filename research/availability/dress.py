"""Exercise the forward issue and grading path in an isolated temporary ledger."""

import json
import tempfile
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from research.arena.data import require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.race.store import Store
from research.receipt.project import models
from research.receipt.seed import Trend
from statseye.core import canonical, digest, instant, stamp
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .data import HERE, ROOT
from .pilot import LEAD, UNTIL, grade, issue, register, summarize, verify
from .transfer import frozen


def run():
    check = json.loads((HERE / "check.json").read_text())
    engine = Engine()
    trial, model = register(engine)
    w9 = models(engine)
    inputs = w9, Trend(w9["trend"]), Catalog(Path(".data/nba"), 2027), frozen()
    batches = []
    with (
        tempfile.TemporaryDirectory() as directory,
        Reader() as db,
        closing(Decisions(trial)) as src,
        closing(Store(Path(directory) / "rehearsal.sqlite", model)) as store,
    ):
        games, labels = facts(db.view(engine.scope), now())
        for e in sorted(check["coverage"]):
            tip = instant(games[e].data["starts_at"])
            t = tip - timedelta(minutes=LEAD)
            row = src.select(e, tip, t)
            # Move only the test harness calendar check into the pilot window.

            s = SimpleNamespace(event_id=e, data=dict(games[e].data, status="scheduled"))
            with patch("research.receipt.grade.START", instant("2026-12-13T05:00:00Z")):

                def clock(t=t):
                    return t

                require(issue(engine, db, row, s, store, inputs, clock), "missed rehearsal")
                require(not issue(engine, db, row, s, store, inputs, clock), "duplicate issue")
            recorded = store.select(e, tip, t)
            verify(recorded, model)
            alt = recorded["alternative"]
            players = labels[e].data["players"]
            minutes = {pid: players.get(pid, {}).get("min", 0) for pid in alt["players"]}
            batches.append((alt, minutes))
        require(
            store.db.execute("SELECT count(*) FROM decisions").fetchone()[0] == 6, "ledger mismatch"
        )
        with (
            patch("research.receipt.grade.START", instant("2026-12-13T05:00:00Z")),
            patch("research.receipt.grade.END", instant("2026-12-14T05:00:00Z")),
        ):
            early = grade(store, db.view(engine.scope), instant("2026-12-14T03:00:00Z"))
            require(early["result"]["games"] == 0, "premature grade")
            final = grade(store, db.view(engine.scope), UNTIL)
    summary = summarize(batches, True)
    require(
        final["result"]["games"] == 6 and final["result"]["scores"] == summary["scores"],
        "grade mismatch",
    )
    require(
        digest(canonical([r for r, _ in batches])) == check["forecasts"]
        and summary["scores"] == check["summary"]["scores"],
        "rehearsal mismatch",
    )
    result = dict(
        trial=trial,
        model=model,
        until=stamp(UNTIL),
        games=len(batches),
        n=summary["n"],
        forecasts=check["forecasts"],
        missing=summary["missing"],
    )
    print(result)
    write(ROOT / "dress.json", result)


if __name__ == "__main__":
    run()
