import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta

import pytest
from conftest import MIN, S, T, fact
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Conflict, Fact, Ledger, Scope
from statseye.core import instant, stamp


@pytest.mark.parametrize(
    "fields",
    [
        {"source": ""},
        {"subject": " leading"},
        {"event_id": "abc\n12"},
        {"kind": 2},
        {"revision": True},
        {"revision": 2**63},
        {"revision": -1},
        {"value": {"x": float("inf")}},
        {"value": {0: "bad"}},
        {"value": {"x": (1,)}},
        {"value": None},
        {"value": []},
        {"received_at": datetime(2022, 1, 1)},
        {"received_at": None},
        {"published_at": "today"},
        {"published_at": "2026-01-01T01:02:03+03:75"},
        {"received_at": "2026-01-01T00:00:00.0000001Z"},
        {"basis": "estimated"},
        {"basis": "reported"},
        {"basis": "trustme"},
        {"withdrawn": True},
        {"kind": "schedule", "value": {"status": "scheduled"}},
        {"kind": "schedule", "value": {"status": "cancelled", "participants": ["a", "a"]}},
        {"kind": "schedule", "value": {"status": "??? "}},
        {"kind": "result", "subject": "team"},
    ],
)
def test_invalid(fields):
    with pytest.raises(ValueError):
        fact(**fields)


def test_utc_and_subseconds():
    assert stamp("2026-11-01T01:30:00-04:00") == "2026-11-01T05:30:00.000000Z"
    assert instant("2026-11-01T01:30:00-05:00") - instant("2026-11-01T01:30:00-04:00") == 60 * MIN
    assert instant(stamp(T + timedelta(microseconds=10))) == T + timedelta(microseconds=10)


def test_immutable_and_json_roundtrip():
    obj = {"a": [0, None, {"abc": "Å"}]}
    f = fact(value=obj)
    obj["a"].clear()
    copy = f.to_dict()
    copy["value"]["a"].clear()
    assert f.data["a"] == [0, None, {"abc": "Å"}]
    assert Fact.from_dict(f.to_dict()) == f
    with pytest.raises(FrozenInstanceError):
        f.revision = 1
    with pytest.raises(ValueError):
        Fact.from_dict(f.to_dict() | {"unexpected": 1})
    with pytest.raises(ValueError):
        Fact.from_dict({})


def test_availability_clock_and_effective_time(ledger):
    for i in range(3):
        times = [T, T + MIN, T + 2 * MIN]
        times[i] = T + 3 * MIN
        f = fact(
            published_at=times[0],
            received_at=times[1],
            ready_at=times[2],
            effective_at=T + timedelta(days=30),
            subject=str(i),
        )
        ledger.append([f])
    view = ledger.view(S)
    assert not list(view.at(T + 3 * MIN - timedelta(microseconds=1)))
    assert len(list(view.at(T + 3 * MIN))) == 3


def test_atomicity_conflicts_and_retries(ledger):
    x = fact(value={"b": 2, "a": 1})
    y = fact(value={"a": 1, "b": 2})
    assert ledger.append([]).watermark == 0
    receipt = ledger.append([x, y], provenance={"provider": "one"})
    assert (receipt.inserted, receipt.duplicates) == (1, 1)
    assert ledger.append([y]).watermark == 1
    with pytest.raises(Conflict):
        ledger.append([fact(subject="new"), fact()])

    def broken():
        yield fact(revision=7)
        raise RuntimeError("provider failed")

    with pytest.raises(RuntimeError, match="provider failed"):
        ledger.append(broken())
    with pytest.raises(ValueError):
        ledger.append([1])
    assert ledger.verify() == 1
    assert list(ledger.batches())[0]["provenance"] == {"provider": "one"}
    assert ledger.watermark == 1


def test_sources_and_scopes(ledger):
    facts = [
        fact(source="other"),
        fact(),
        fact(subject="p2"),
        fact(event_id="other"),
        fact(kind="weather"),
    ]
    other = Scope("tennis", "atp", "2026")
    ledger.append([*facts, fact(scope=other)])
    v = ledger.view(S)
    assert len(list(v.at(T))) == 5 and len(list(v.at(T, kind="status"))) == 4
    assert len(v.snapshot("game", T).facts) == 4
    assert ledger.view(other).snapshot("game", T).facts == (fact(scope=other),)
    assert not v.snapshot("' OR 1=1", T).facts


def test_reported_revision_never_shadows_recorded(ledger):
    ledger.append(
        [fact(), fact(1, revision=2, basis="reported", published_at=T + MIN, received_at=None)]
    )
    assert list(ledger.view(S).at(T + MIN)) == [fact()]
    assert [f.revision for f in ledger.view(S, mode="historical").at(T + MIN)] == [2]


def test_pinned_view_concurrent_backfill(tmp_path):
    path = tmp_path / "db"
    with Ledger(path) as reader, Ledger(path) as writer:
        reader.append([fact(), fact(1, subject="kept")])
        old = reader.view(S)
        changes = old.changes(T + MIN)
        assert next(changes) == fact()
        writer.append([fact(-1, revision=2)])
        assert list(changes) == [fact(1, subject="kept")]
        assert list(old.at(T)) == [fact()]
        assert list(reader.view(S).at(T)) == [fact(-1, revision=2)]
    with Ledger(path) as db:
        assert db.view(S, watermark=1).snapshot("game", T).facts == (fact(),)
        assert not list(db.view(S, watermark=0).at(T))
        for args in [{"mode": "all"}, {"watermark": 3}, {"watermark": -1}]:
            with pytest.raises(ValueError):
                db.view(S, **args)


def test_competing_writers(tmp_path):
    path = tmp_path / "db"
    with Ledger(path):
        pass

    def write(i):
        with Ledger(path) as db:
            return db.append([fact(subject=str(i % 3))]).inserted

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(write, range(24))) == 3
    with Ledger(path) as db:
        assert db.watermark == db.verify() == 3


def test_guards_and_integrity(ledger):
    ledger.append([fact()])
    for sql in ("delete from facts", "update batches set id=4"):
        with pytest.raises(sqlite3.IntegrityError):
            ledger._db.execute(sql)
    ledger._db.execute("DROP TRIGGER prevent_UPDATE_facts")
    ledger._db.execute("UPDATE facts SET hash='invalid'")
    with pytest.raises(ValueError, match="integrity"):
        ledger.verify()


def test_reject_foreign_db(tmp_path):
    path = tmp_path / "foreign"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE existing (data TEXT)")
    db.close()
    with pytest.raises(ValueError, match="nonempty"):
        Ledger(path)
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version=100")
    db.close()
    with pytest.raises(ValueError, match="unsupported"):
        Ledger(path)


@given(
    st.lists(
        st.tuples(st.integers(0, 8), st.sampled_from(["a", "b", "c"]), st.booleans()), max_size=40
    )
)
@settings(max_examples=100, deadline=None)
def test_asof_matches_independent_oracle(updates):
    events = [
        fact(n, subject=subject, revision=i, withdrawn=remove, value=None if remove else {"i": i})
        for i, (n, subject, remove) in enumerate(updates)
    ]
    with Ledger(":memory:") as db:
        db.append(reversed(events))
        view = db.view(S)
        stream = list(view.changes(T + 8 * MIN))
        assert len({(f.available_at, f.key) for f in stream}) == len(stream)
        for t in range(9):
            cutoff = T + t * MIN
            seen = {}
            for f in events:
                if f.available_at <= cutoff:
                    seen[f.key] = f
            expected = {k: v for k, v in seen.items() if not v.withdrawn}
            assert {f.key: f for f in view.at(cutoff)} == expected
            replay = {f.key: f for f in stream if f.available_at <= cutoff}
            assert replay == seen


def test_event_snapshot_does_not_scan_unrelated_events(ledger):
    ledger.append(fact(event_id=str(i)) for i in range(2000))
    v = ledger.view(S)
    # Limit SQLite VM work instead of making a machine-dependent wall-clock assertion.
    ledger._db.set_progress_handler(lambda: 1, 5000)
    try:
        assert v.snapshot("1999", T).facts == (fact(event_id="1999"),)
    finally:
        ledger._db.set_progress_handler(None, 0)


def test_backup_keeps_committed_state_and_refuses_bad_source(ledger, tmp_path):
    ledger.append([fact()])
    path = tmp_path / "copy.sqlite"
    with Ledger(tmp_path / "data.sqlite") as writer:
        writer.append([fact(1, revision=2)])
        assert ledger.backup(path) == 2
        writer.append([fact(2, revision=3)])
    with pytest.raises(FileExistsError):
        ledger.backup(path)
    with Ledger(path) as copy:
        assert copy.verify() == copy.watermark == 2
        assert copy.view(S).snapshot("game", T + 3 * MIN).facts == (fact(1, revision=2),)
    ledger._db.execute("DROP TRIGGER prevent_UPDATE_facts")
    ledger._db.execute("UPDATE facts SET hash='invalid'")
    with pytest.raises(ValueError, match="integrity"):
        ledger.backup(tmp_path / "broken.sqlite")
    assert not (tmp_path / "broken.sqlite").exists()


def test_no_dirty_reads_or_backups_inside_transaction(ledger, tmp_path):
    def producer():
        yield fact()
        with pytest.raises(RuntimeError, match="uncommitted"):
            ledger.view(S)
        with pytest.raises(RuntimeError, match="uncommitted"):
            ledger.backup(tmp_path / "partial.sqlite")

    assert ledger.append(producer()).inserted == 1
