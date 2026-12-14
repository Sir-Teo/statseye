import sqlite3

import pytest

from statseye.journal import Journal


def test_restart_preserves_order_and_prevents_a_stale_writer(tmp_path):
    p = tmp_path / "journal space #1.db"
    with Journal(p, "v1") as a, Journal(p, "v1") as b:
        head = a.append("issue", "x", {"name": "José"}, after=a.initial)
        with pytest.raises(ValueError):
            b.append("issue", "y", {}, after=b.initial)
        with pytest.raises(sqlite3.IntegrityError):
            a.append("issue", "x", {}, after=head)
        with pytest.raises(ValueError):
            a.append("bad", "x", {"x": float("nan")}, after=head)
        second = b.append("grade", "x", {"result": 0}, after=head)
    with Journal(p, "v1", read_only=True) as a:
        rows = list(a.replay())
        assert [v.head for v in rows] == [head, second]
        assert rows[0].payload == {"name": "José"} and rows[1].sequence == 2
        with pytest.raises(sqlite3.OperationalError):
            a.append("grade", "y", {}, after=second)
    with pytest.raises(ValueError):
        Journal(p, "v2")


def test_rejects_external_rewrite(tmp_path):
    p = tmp_path / "journal.db"
    with Journal(p, "v1") as a:
        a.append("issue", "x", {}, after=a.initial)
        for sql in (
            "DELETE FROM journal_entries",
            "UPDATE journal_entries SET kind='other'",
            "INSERT OR REPLACE INTO journal_entries SELECT * FROM journal_entries",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                a._db.execute(sql)
        a._db.execute("DROP TRIGGER preserve_body")
        a._db.execute("UPDATE journal_entries SET kind='other'")
        with pytest.raises(ValueError, match="chain"):
            list(a.replay())
