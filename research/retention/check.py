"""Cold replay of December 13 through the actual worker, using disposable storage."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Reader
from statseye.core import canonical, digest, instant
from statseye.journal import Journal
from statseye.observation import ObservationModel

from . import pilot
from .archive import records
from .books import HERE, ROOT, SEC
from .model import aggregate


def run():
    rows = records()
    ref = json.loads((HERE / "seed.json").read_text())
    clocks = sorted(set(instant(v["deadline"]) + delta * SEC for v in rows for delta in (-14, 391)))
    keys = ("lines", "lead", "event", "deadline", "predictions")
    with (
        TemporaryDirectory() as temp,
        Reader() as db,
        patch.object(pilot, "START", instant("2026-12-13T05:00:00Z")),
        patch.object(pilot, "seed", ObservationModel),
    ):
        file = Path(temp) / "replay.sqlite"
        with Journal(file, "dry-run") as log:
            trial = pilot.Trial(db, log)
            for i, t in enumerate(clocks):
                if i == len(clocks) // 2:
                    trial = pilot.Trial(db, log)
                trial.cycle(lambda t=t: t)
            result = aggregate(trial.grades)
            trace = [
                digest(canonical({k: r.payload[k] for k in keys}))
                for r in log.replay()
                if r.kind == "issue"
            ]
            require(
                not trial.pending
                and not trial.void
                and ref["summary"] == result
                and ref["trace"] == trace,
                "worker drift",
            )
        with Journal(file, "dry-run", read_only=True) as log:
            again = pilot.Trial(db, log)
            require(again.head == trial.head and again.grades == trial.grades, "restart drift")
        report = dict(
            seed=checksum(HERE / "seed.json"),
            predictions=digest(canonical(trace)),
            grades=digest(canonical(again.grades)),
            issued=len(again.issued),
            resolved=len(again.grades),
            sides=result["quotes"],
        )
        write(ROOT / "check.json", report)
        print(report)


if __name__ == "__main__":
    run()
