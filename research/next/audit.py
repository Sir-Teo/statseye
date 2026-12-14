"""Rebuild archived shadow estimations from pinned pregame snapshots."""

import json
from contextlib import closing
from datetime import timedelta

from research.arena.data import checksum, require
from research.race.models import ROOT as RACE
from statseye.core import canonical, digest, instant

from .shadow import FOLDER, MODEL, Decisions, Engine, Reader, forecast


def verify():
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    engine = Engine()
    model = json.loads(MODEL.read_text())
    records = [json.loads(p.read_text()) for p in FOLDER.glob("*.json")]
    require(records, "no archived H1 forecasts")
    count = 0
    seen = set()
    with Reader() as db, closing(Decisions(trial)) as store:
        for record in sorted(records, key=lambda r: r["issued"]):
            key = record["decision"]
            require(
                key not in seen and record["trial"] == trial and record["model"] == checksum(MODEL),
                "identity drift",
            )
            seen.add(key)
            (row,) = store.rows("AND hash=?", (key,))
            at = instant(record["issued"])
            require(
                record["event"] == row["event"]
                and digest(canonical(row)) == key
                and instant(row["finished"])
                <= at
                <= instant(row["starts"]) - timedelta(minutes=30),
                "misdated shadow forecast",
            )
            expected = [r for r in forecast(db, row, engine, model) if instant(r["expires"]) > at]
            require(canonical(expected) == canonical(record["lines"]), "changed shadow forecast")
            count += len(expected)
    return dict(snapshots=len(seen), lines=count, trial=trial, model=checksum(MODEL))


if __name__ == "__main__":
    print(json.dumps(verify()))
