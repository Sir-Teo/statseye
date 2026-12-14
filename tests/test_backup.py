import sqlite3
from contextlib import closing

import pytest

from statseye import Ledger
from tools.backup import snapshot, verify


def test_consistent_snapshot_and_corruption(tmp_path):
    source = tmp_path / "data"
    live = source / "live"
    live.mkdir(parents=True)
    with Ledger(live / "observations.sqlite") as ledger:
        pin = ledger.watermark
    (live / "polls.jsonl").write_bytes(b'{}\n{"partial"')
    with closing(sqlite3.connect(source / "pilot.sqlite")) as db:
        db.execute("pragma journal_mode=wal")
        db.execute("create table events(x)")
        db.execute("insert into events values(1)")
        db.commit()
        db.execute("insert into events values(2)")
        dest = snapshot(source, tmp_path / "copies")
    manifest = verify(dest)
    assert manifest["watermark"] == pin and manifest["databases"] == 2
    assert (dest / "live/polls.jsonl").read_bytes() == b"{}\n"
    with closing(sqlite3.connect(dest / "pilot.sqlite")) as db:
        assert db.execute("select * from events").fetchall() == [(1,)]
    (dest / "live/polls.jsonl").write_bytes(b"")
    with pytest.raises(ValueError, match="mismatch"):
        verify(dest)
    with pytest.raises(ValueError, match="outside"):
        snapshot(source, source / "nested")
