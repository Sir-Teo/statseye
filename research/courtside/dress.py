"""W236–238 integration on four mature, previously studied events. Temporary journal only."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.arena.data import require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts, monday
from research.race.project import Engine
from research.receipt.project import models, project
from research.receipt.seed import Trend
from research.retention.books import SEC
from research.stints.live import ASOF
from statseye.core import canonical, instant, stamp
from statseye.journal import Journal

from . import pilot
from .books import SERIES, tag_for
from .model import HERE, ROOT
from .project import artifacts, hashes

AT = instant("2026-12-14T11:40:00Z")


def pages(tag, cut):
    out = {}
    for series, suffix, line, q in zip(
        SERIES,
        (tag[-3:], tag[-6:-3] + "5", "223"),
        (None, 4.5, 222.5),
        (0.56, 0.32, 0.49),
        strict=True,
    ):
        event = series + "-" + tag
        item = dict(
            event_ticker=event,
            ticker=event + "-" + suffix,
            market_type="binary",
            floor_strike=line,
            strike_type="greater",
            status="active",
            open_time=stamp(cut - 200 * SEC),
            close_time=stamp(cut + 8000 * SEC),
            yes_bid_dollars=str(q - 0.01),
            yes_ask_dollars=str(q),
        )
        out[series] = dict(
            start=stamp(cut - 60 * SEC),
            published=stamp(cut - 60 * SEC),
            received=stamp(cut - 59 * SEC),
            body=canonical(dict(cursor="", markets=[item])),
        )
    return out


class Appearance:
    trial = "historical_dry_run"

    def __init__(self):
        self.rows = {}

    def select(self, event, tip, cut):
        return self.rows[event, cut]


def run():
    engine = Engine()
    model = models(engine)
    trend = Trend(model["trend"])
    pin = json.loads((HERE / "replay.json").read_text())["settings"]
    ref = json.loads((HERE / "check.json").read_text())["games"]
    trial = json.loads((HERE.parent / "receipt/check.json").read_text())["trial"]
    receipt = Appearance()
    with (
        TemporaryDirectory() as tmp,
        Reader() as db,
        closing(Decisions(trial)) as src,
        patch.object(pilot, "slate", lambda v: v.event_id in ref),
    ):
        a = artifacts(db, engine)

        def fresh():
            return pilot.Experiment(db, src, receipt, engine, a, pin)

        dbfile = Path(tmp) / "dry.sqlite"
        schedules, _ = facts(db.view(engine.scope), ASOF)
        with Journal(dbfile, "dry") as log:
            test = pilot.Trial(fresh(), log)
            for event, control in sorted(ref.items()):
                s = schedules[event]
                tip = instant(s.data["starts_at"])
                if tip + 43200 * SEC > AT:
                    continue
                teams = s.data["participants"]
                for lead in pilot.LEADS:
                    cut = tip - lead * 60 * SEC
                    k = pilot.key(event, lead)
                    parent = src.select(event, tip, cut)
                    if lead in (30, 15):
                        item = project(engine, db, parent, model, trend)
                        item.update(
                            lead=lead,
                            model=receipt.trial,
                            source_trial=src.trial,
                            source_finished=parent["finished"],
                            finished=parent["finished"],
                            week=stamp(monday(instant(parent["cutoff"]))),
                        )
                        receipt.rows[event, cut] = item
                    test.save(
                        "book",
                        k,
                        dict(
                            event=event,
                            lead=lead,
                            teams=teams,
                            starts=stamp(tip),
                            start=stamp(cut - 62 * SEC),
                            done=stamp(cut - 57 * SEC),
                            pages=pages(tag_for(teams, tip), cut),
                        ),
                    )
                    test.step(s, lead, clock=lambda cut=cut: cut + 47 * SEC)
                    row = test.exp.rows[k]
                    require(len(row["quotes"]) == 3, "missing synthetic prices")
                    if lead == 30:
                        require(row["w19"] == control["w19"], "model drift")
                    if lead == 15:
                        require(len(row["questions"]["lines"]) == control["lines"], "prop drift")
            result = test.cycle(lambda: AT)
            require(
                result["resolved"] == result["issued"] == 16
                and result["paired"] == 4
                and not result["errors"],
                "wrong count",
            )
            summary = result["summary"]
            head = test.head
        with Journal(dbfile, "dry", read_only=True) as log:
            replay = pilot.Trial(fresh(), log)
            require(
                replay.head == head
                and canonical(pilot.report(replay.exp.grades.values())) == canonical(summary),
                "restart drift",
            )
        output = dict(
            synthetic_game_quotes=True,
            issued=result["issued"],
            resolved=result["resolved"],
            paired=result["paired"],
            volume=summary["volume"],
            summary=hashes(summary),
        )
        write(ROOT / "dress.json", output)
        print(output)


if __name__ == "__main__":
    run()
