"""Historical integration and depth coverage only. Never write retrospective decisions."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.execution.live import simulate
from research.next.liquidity import load, observation
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.redistribution import live as w11
from research.redistribution.grade import tight
from research.redistribution.pilot import offers
from research.rotation.pilot import project as w4
from research.stints import live as w12
from statseye.core import canonical, digest, instant

from .archive import save
from .project import pregame, questions, setup


def run():
    engine = Engine()
    a11 = w11.setup(engine)
    rec = models(engine)
    trend = Trend(rec["trend"])
    expected = json.loads((w11.HERE / "check.json").read_text())
    expected12 = json.loads((w12.HERE / "check.json").read_text())
    tape, _, _ = load()
    rows = {}
    with Reader() as db, closing(Decisions(expected["trial"])) as src:
        a = setup(db, engine)
        games, _ = facts(db.view(engine.scope), w12.ASOF)
        for event, ref in expected["games"].items():
            tip = instant(games[event].data["starts_at"])
            out = {}
            for lead in (30, 15):
                deadline = tip - timedelta(minutes=lead)
                row = src.select(event, tip, deadline)
                if lead == 30:
                    entry = project(engine, db, row, rec, trend)
                    players = w11.project_game(db, engine, a11, row, entry)
                    require(digest(canonical(players)) == ref["hash"], "W11 mismatch")
                    early = dict(row, players=players)
                    control = {v["key"]: v for v in w4(a["w4"], engine, db, row)}
                    ids, probs, _ = pregame(db, engine, a, row, early)
                    updates = {}
                else:
                    players, updates = w12.project_game(db, engine, a["w12"], early, row)
                    require(
                        digest(canonical(players)) == expected12["games"][event]["hash"],
                        "W12 mismatch",
                    )
                    for i, p in enumerate(ids):
                        for stat, v in probs["W12"].items():
                            require(
                                players[p]["mass"]["pregame"][stat] == v[i].tolist(),
                                "W12 inference",
                            )
                parent = dict(
                    row,
                    players=players,
                    source=digest(canonical(row)),
                    lines=offers(db, engine, row, instant(row["finished"])),
                    lineups=updates,
                )
                lines = questions(db, engine, a, row, parent, lead)
                require(lines == questions(db, engine, a, row, parent, lead), "unstable forecasts")
                if lead == 30:
                    for v in lines:
                        base = control[v["key"]]
                        require(
                            abs(v["W4"] - base["corrected"]) < 1e-9
                            and abs(v["sports_W4"] - base["sports"]) < 1e-9,
                            "W4 drift",
                        )
                else:
                    require(
                        all(v["updated"] or v["confirmed"] == v["W12"] for v in lines),
                        "no news drift",
                    )
                eligible = [v for v in lines if tight(v, deadline)]
                info = dict(
                    n=len(lines),
                    tight=len(eligible),
                    updated=sum(r["updated"] for r in eligible),
                    hash=digest(canonical(lines)),
                )
                if event in tape:
                    info["observed"] = {}
                    for delay in (60, 180, 300):
                        found = {}
                        for v in eligible:
                            hit = observation(tape[event], v["key"], deadline.timestamp() + delay)
                            if hit and hit[1] is not None:
                                found[v["key"]] = hit[1]
                        scenario = {}
                        for name in (
                            ("W4", "W12", "risk", "full") if lead == 30 else ("W12", "confirmed")
                        ):
                            detail = simulate(eligible, found, {}, name, 100)
                            scenario[name] = {
                                k: detail.get(k, 0)
                                for k in ("signals", "matched", "visible_10", "visible_100")
                            }
                        info["observed"][delay] = dict(books=len(found), models=scenario)
                out[lead] = info
            rows[event] = out
            print(event, [v["tight"] for v in out.values()], flush=True)
    save("check", dict(versions=a["versions"], games=rows))


if __name__ == "__main__":
    run()
