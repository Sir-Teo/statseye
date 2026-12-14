"""Read-only December 13 integration check. No prospective insertions."""

from contextlib import closing
from datetime import timedelta

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.pilot import identity
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.rotation.pilot import project as w4
from statseye.core import canonical, digest, instant

from .features import save
from .live import box, project_game, setup
from .pilot import offers


def run():
    engine = Engine()
    a = setup(engine)
    receipts = models(engine)
    trial, model = identity(engine)
    trend = Trend(receipts["trend"])
    out = {}
    at = instant("2026-12-14T04:00:00Z")
    with Reader() as db, closing(Decisions(trial)) as src:
        view = db.view(engine.scope)
        games, labels = facts(view, at)
        recovered = [box(view, games[k], r) for k, r in labels.items()]
        for event, s in sorted(games.items()):
            tip = instant(s.data["starts_at"])
            if not instant("2026-12-13T05:00:00Z") <= tip < instant("2026-12-14T05:00:00Z"):
                continue
            row = src.select(event, tip, tip - timedelta(minutes=30))
            entry = project(engine, db, row, receipts, trend)
            players = project_game(db, engine, a, row, entry)
            require(players == project_game(db, engine, a, row, entry), "unstable projection")
            lines = w4(a["w4"], engine, db, row)
            saved = offers(db, engine, row, instant(row["finished"]))
            require({r["key"] for r in saved} == {r["key"] for r in lines}, "quotes drift")
            for r in lines:
                v = players[r["pid"]]
                require(
                    abs(sum(v["mass"]["W4"][r["stat"]][r["threshold"] :]) - r["sports"]) < 1e-9
                    and abs(v["W4"][0] - r["minutes"]) < 1e-9,
                    "W4 drift",
                )
            out[event] = dict(
                players=len(players), lines=len(lines), hash=digest(canonical(players))
            )
    result = dict(
        games=out,
        boxes=len(recovered),
        positive_minutes=sum(len(v) for game in recovered for v in game.values()),
        trial=trial,
        model=model,
        W4=a["version"],
    )
    save("check", result)
    print(result)


if __name__ == "__main__":
    run()
