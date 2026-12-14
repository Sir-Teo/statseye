"""Replay six earlier games without inserting decisions or scoring them prospectively."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.redistribution.grade import tight
from research.redistribution.pilot import models as versions
from research.redistribution.pilot import offers
from statseye.core import canonical, digest, instant, stamp

from .live import ASOF, confirmations, project_game, setup, snapshot
from .source import save


def run():
    engine = Engine()
    prev = w11.setup(engine)
    trial, _, anchor = versions(engine, prev)
    source = json.loads((w11.HERE / "check.json").read_text())
    receipts = models(engine)
    trend = Trend(receipts["trend"])
    coverage = {str(t): dict(teams=0, matched=0, verified=0) for t in (90, 30, 15, 5)}
    out = {}
    with Reader() as db, closing(Decisions(trial)) as src:
        a = setup(engine, db)
        games, _ = facts(db.view(engine.scope), ASOF)
        for event, ref in source["games"].items():
            tip = instant(games[event].data["starts_at"])
            rows = {}
            for lead, v in coverage.items():
                row = src.select(event, tip, tip - timedelta(minutes=int(lead)))
                rows[lead] = row
                _, snap, _ = snapshot(db, engine, row)
                found = confirmations(snap, row["teams"], instant(row["heartbeat"]))
                v["teams"] += len(found)
                for team, news in found.items():
                    if (event, team) in a["data"]:
                        v["verified"] += 1
                        v["matched"] += int(set(news["five"]) == a["data"][event, team][0])
            row = rows["30"]
            entry = project(engine, db, row, receipts, trend)
            baseline = w11.project_game(db, engine, prev, row, entry)
            require(digest(canonical(baseline)) == ref["hash"], "W11 mismatch")
            old = dict(row, players=baseline)
            new = rows["15"]
            players, lineups = project_game(db, engine, a, old, new)
            require(
                (players, lineups) == project_game(db, engine, a, old, new), "unstable forecasts"
            )
            for v in players.values():
                if v["team"] not in lineups:
                    require(
                        v["confirmed"] == v["pregame"]
                        and v["mass"]["pregame"] == v["mass"]["confirmed"],
                        "unconfirmed drift",
                    )
            lines = offers(db, engine, new, instant(new["finished"]))
            require(all(r["player"] in players for r in lines), "missing candidate")
            out[event] = dict(
                players=len(players),
                teams=len(lineups),
                lines=len(lines),
                tight=sum(tight(r, tip - timedelta(minutes=15)) for r in lines),
                hash=digest(canonical(players)),
            )
    info = dict(
        games=out,
        trial=trial,
        anchor=anchor,
        coverage=coverage,
        history=digest(canonical({e: stamp(t) for e, t in a["ready"].items()})),
    )
    save("check", info)
    print(info)


if __name__ == "__main__":
    run()
