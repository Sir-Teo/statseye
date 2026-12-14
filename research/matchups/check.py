"""Read-only handoff tests on earlier records. Never insert archived predictions."""

import json
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.frontier.counts import STATS5
from research.possessions.live import forecast, ref
from research.possessions.pilot import verify_parent
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.stints.live import ASOF
from statseye.core import canonical, digest, instant

from .live import forecast as matchup
from .live import setup
from .state import save


def run():
    engine = Engine()
    a11 = w11.setup(engine)
    rec = models(engine)
    trend = Trend(rec["trend"])
    expected = json.loads((w11.HERE / "check.json").read_text())
    games = {}
    target = json.loads((w11.HERE.parent / "possessions" / "check.json").read_text())
    with Reader() as db, closing(Decisions(expected["trial"])) as src:
        a = setup(db, engine)
        schedules, _ = facts(db.view(engine.scope), ASOF)
        for event, v in expected["games"].items():
            tip = instant(schedules[event].data["starts_at"])
            row = src.select(event, tip, tip - timedelta(minutes=30))
            entry = project(engine, db, row, rec, trend)
            players = w11.project_game(db, engine, a11, row, entry)
            require(digest(canonical(players)) == v["hash"], "W11 drift")
            # For this structural test only, simulate a zero-latency handoff. No ledger insert.
            parent = dict(
                row,
                players=players,
                source=digest(canonical(row)),
                model=a["versions"]["W11"],
                receipt_finished=row["finished"],
                finished=row["finished"],
            )
            verify_parent(row, parent, schedules[event], engine.model, a["versions"]["W11"])
            ids, probs, _ = ref.pregame(db, engine, a, row, parent)
            item = forecast(db, engine, a, row, parent)
            require(item == forecast(db, engine, a, row, parent), "unstable distribution")
            for i, k in enumerate(ids):
                for stat in STATS5:
                    require(
                        np.allclose(
                            probs["full"][stat][i], item[k]["mass"]["W13"][stat], atol=1e-10, rtol=0
                        ),
                        "parent model mismatch",
                    )
            require(digest(canonical(item)) == target["games"][event]["hash"], "W17 drift")
            # Only a historical handoff test. No claim of historical model availability.
            record = dict(players=item)
            output = matchup(db, engine, a, row, parent, record)
            require(output == matchup(db, engine, a, row, parent, record), "unstable correction")
            require(
                all(
                    min(v) >= 0 and abs(sum(v) - 1) < 1e-10
                    for athlete in output.values()
                    for v in athlete["mass"].values()
                ),
                "bad correction",
            )
            games[event] = dict(players=len(ids), hash=digest(canonical(output)))
    save("check", dict(games=games, parent=a["parent"]))
    print(games)


if __name__ == "__main__":
    run()
