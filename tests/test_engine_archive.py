"""Opt-in conformance run on a slice of the real NBA archive.

The archive carries reconstructed availability times, not original receipt
times. This checks the engine at realistic volume and shape. It says
nothing about how faithful those times are.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye import Ledger
from statseye.core import instant
from statseye.engine import BASKETBALL, Engine, OnlineOutcome, home
from statseye.engine.conformance import incremental_replay, temporal_invariance
from statseye.nba import SOURCE, import_season, scope
from statseye.strength import Rules

ROOT = os.environ.get("STATSEYE_NBA_CACHE")
YEAR, GAMES = 2026, 128
LEAD = timedelta(minutes=30)
END = datetime(YEAR, 7, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)


@pytest.mark.skipif(not ROOT, reason="set STATSEYE_NBA_CACHE to the 25 pinned Parquet files")
def test_rating_adapter_conforms_on_a_slice_of_the_real_archive(tmp_path):
    with Ledger(tmp_path / "season.sqlite") as db:
        import_season(db, Path(ROOT), YEAR)
        view = db.view(scope(YEAR), mode="historical")
        starts = {f.event_id: instant(f.data["starts_at"]) for f in view.at(END, kind="schedule")}
        chosen = set(sorted(starts, key=lambda e: (starts[e], e))[:GAMES])
        facts = [f for f in view.changes(END) if f.event_id in chosen]
    deadlines = sorted(starts[e] - LEAD for e in chosen)
    released = {f.event_id: f.available_at for f in facts if f.kind == "result" and not f.withdrawn}
    assert len(chosen) == len(released) == GAMES and len(facts) > 8 * GAMES
    opened = []

    def register(db):
        ratings = OnlineOutcome.from_ledger(
            BASKETBALL,
            [db.view(scope(YEAR), mode="historical")],
            source=SOURCE,
            lead=LEAD,
            rules=Rules(13, 2),
            until=END,
        )
        engine = Engine()
        engine.register("nba", BASKETBALL, [ratings])
        return engine

    def ledger():
        opened.append(Ledger(tmp_path / f"{len(opened)}.sqlite"))
        return opened[-1]

    def build(visible):
        db = ledger()
        if visible:
            db.append(visible)
        return register(db)

    grown = ledger()

    def grow(new):
        if new:
            grown.append(new)
        return register(grown)

    deadline = deadlines[GAMES // 2]
    release = sorted(released.values())[3 * GAMES // 4]
    cutoffs = [
        *(deadline + n * SECOND for n in (-1, 0, 1)),
        *(release + n * SECOND for n in (-1, 0, 1)),
        END,
    ]
    read = dict(key="nba", questions=[home.wins()])
    try:
        for cutoff in cutoffs:
            seen = temporal_invariance(build, facts, cutoff, **read)["pregame"]
            # Counts worked out from the raw facts, independently of the engine.
            issued = sum(d <= cutoff for d in deadlines)
            graded = sum(at <= cutoff for at in released.values())
            assert len(seen["forecasts"]) == len(seen["replay"]) == issued
            assert seen["scores"]["outcomes"] == ({"released": graded} if graded else {})
            assert seen["scores"]["pending"] == issued - graded
        readings = incremental_replay(grow, build, facts, cutoffs, **read)
        assert len(readings[-1]["pregame"]["forecasts"]) == GAMES
        assert readings[-1]["pregame"]["scores"]["groups"]
    finally:
        for db in opened:
            db.close()
