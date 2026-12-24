"""The recorded service as it stood at one moment: its ledgers copied read-only and pinned, read
as a place, and issued on schedule from as the service itself would read them."""

import hashlib
from dataclasses import replace

import pytest

pytest.importorskip("numpy")

from test_engine_season_live import FIRST, HOUR, NAMES, SECOND, SIX, THIRD, made, provider

from statseye import Ledger
from statseye.core import Fact, Scope, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import recorded, synthetic
from statseye.engine.season.application import Application, Place
from statseye.engine.season.competition import REGULAR
from statseye.engine.season.issue import Issuer
from statseye.engine.season.places import RULES

COPIED = SECOND + HOUR
"""When the snapshot is begun: after the result, and before the source takes a point back."""
DRAWS = 200


def _bytes(folder):
    """Every file of a folder, by name, size, time and content. The content of a ledger's
    shared-memory index is left out: every reader of a ledger marks there which state of it it
    reads, the service's own as well."""
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns, p.name.endswith("-shm") or hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(folder.iterdir()) if p.is_file()}  # fmt: skip


def _open(into):
    return recorded.open(into, synthetic.four(), team=NAMES.get,
                         stage=lambda id, value: (REGULAR, True), provider=provider())  # fmt: skip


def _seen(season):
    return [(x.id, x.status, x.result, x.starts) for x in season.fixtures]


@pytest.fixture
def service(tmp_path):
    night = made(tmp_path)
    assert night.supply.poll(COPIED) > 0
    yield night
    night.close()


def test_a_snapshot_copies_without_writing_and_reads_as_the_service_did(service, tmp_path):
    before = {name: _bytes(tmp_path / name) for name in ("live", "follower")}
    pin = recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                            clock=lambda: COPIED)  # fmt: skip
    assert {name: _bytes(tmp_path / name) for name in ("live", "follower")} == before
    assert pin["copied"] == stamp(COPIED)
    assert pin["watermarks"] == {"season": service.season.watermark,
                                 "identity": service.names.watermark,
                                 "plays": service.plays.watermark}  # fmt: skip
    assert recorded.pinned(tmp_path / "snap") == pin
    place = _open(tmp_path / "snap")
    assert (place.key, place.start, place.end) == (("basketball", "four"),
                                                   synthetic.four().cutoff, COPIED)  # fmt: skip
    for cutoff in (FIRST, SIX, COPIED):
        assert _seen(place.read(cutoff).season) == _seen(service.records.read(cutoff).season)
    # The service goes on, and the snapshot stays where it was copied.
    assert service.supply.poll(THIRD + HOUR) > 0
    game = {x.id: x for x in place.read(COPIED).season.fixtures}["9006"]
    moved = {x.id: x for x in service.records.read(THIRD + HOUR).season.fixtures}["9006"]
    assert (game.result.home, game.result.away) == (101, 99)
    assert (moved.result.home, moved.result.away) == (101, 98)
    assert _seen(_open(tmp_path / "snap").read(COPIED).season) == _seen(
        place.read(COPIED).season)  # fmt: skip


def test_the_schedule_issues_the_same_from_the_snapshot_as_from_the_service(service, tmp_path):
    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                      clock=lambda: COPIED)  # fmt: skip
    snap = _open(tmp_path / "snap")
    own = Place(snap.sport, snap.competition, "the service's own", "", RULES["basketball"],
                open=lambda: service.records, provider=provider(), start=snap.start,
                end=COPIED)  # fmt: skip
    found = []
    for name, place in (("snap", snap), ("own", own)):
        i = Issuer(Application([place], editions=tmp_path / name), tmp_path / name, draws=DRAWS,
                   clock=lambda: COPIED, replay=True)  # fmt: skip
        for at in (SIX - 4 * HOUR, SIX - HOUR, COPIED):
            told = i.run(at)
            assert not told["failed"], told["failed"]
        found.append([(r["for"], r["slot"], r["edition"]) for r in i.issues()])
    assert found[0] == found[1] and found[0]
    assert ("2026-11-04", "half-hour") in {x[:2] for x in found[0]}


def test_a_snapshot_is_made_apart_and_refused_once_it_has_moved(service, tmp_path):
    with pytest.raises(ValueError, match="is in the service's folder"):
        recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "live" / "snap")
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("")
    with pytest.raises(ValueError, match="is not empty"):
        recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "full")
    with pytest.raises(Unsupported, match="has no archive.json"):
        recorded.snapshot(tmp_path / "follower", tmp_path / "follower", tmp_path / "none")
    with pytest.raises(Unsupported, match="no snapshot of a service"):
        _open(tmp_path / "live")
    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap")
    with pytest.raises(Unsupported, match="not the one .* was made from"):
        recorded.open(tmp_path / "snap", replace(synthetic.four(), cutoff=synthetic.four().cutoff
                                                 + HOUR), team=NAMES.get, stage=None,
                      provider=None)  # fmt: skip
    scope = Scope("basketball", "four", "2027")
    with Ledger(tmp_path / "snap" / "service" / "season.sqlite") as copy:
        copy.append([Fact(event_id="9999", kind="schedule", revision=1, received_at=SIX,
                          scope=scope, source="invented", basis="recorded",
                          value={"participants": ["corran", "dunmere"], "status": "scheduled",
                                 "starts_at": stamp(SIX)})],
                    provenance={"writer": "statseye tests"})  # fmt: skip
    with pytest.raises(ValueError, match="does not stand where it was copied"):
        _open(tmp_path / "snap")


def test_the_command_copies_and_replays_a_snapshot_no_later_than_it_was_copied(
    service, tmp_path, capsys, monkeypatch
):
    import json

    from statseye.engine.season import __main__ as cli

    assert cli.main(["snapshot", str(tmp_path / "live"), str(tmp_path / "follower"),
                     str(tmp_path / "snap")]) == 0  # fmt: skip
    pin = json.loads(capsys.readouterr().out)
    assert pin == recorded.pinned(tmp_path / "snap")
    monkeypatch.setattr(recorded, "nba", lambda into, data, forecast="doubted": _open(into))
    common = ["issue", "--recorded", str(tmp_path / "snap"), "--editions", str(tmp_path / "e"),
              "--draws", str(DRAWS)]  # fmt: skip
    assert cli.main(common) == 2
    assert "replay it with --at" in capsys.readouterr().err
    later = stamp(instant(pin["copied"]) + HOUR)
    assert cli.main([*common, "--at", later]) == 2
    assert "replay no later than that" in capsys.readouterr().err


def test_the_application_reads_a_snapshot_and_what_was_issued_from_it(service, tmp_path, capsys,
                                                                      monkeypatch):  # fmt: skip
    import json

    from statseye.engine.season import __main__ as cli

    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                      clock=lambda: COPIED)  # fmt: skip
    monkeypatch.setattr(recorded, "nba", lambda into, data, forecast="doubted": _open(into))
    issued = tmp_path / "e"
    assert cli.main(["issue", "--recorded", str(tmp_path / "snap"), "--editions", str(issued),
                     "--draws", str(DRAWS), "--at", stamp(SIX - HOUR), "--until", stamp(COPIED),
                     "--every", "30"]) == 0  # fmt: skip
    runs = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert runs and all(x["replay"] and not x["failed"] for x in runs)
    select = json.dumps({"cutoff": stamp(COPIED), "draws": DRAWS})
    assert cli.main(["app", "--recorded", str(tmp_path / "snap"), "--editions",
                     str(issued / "replay"), "--view", "slate", "--select", select,
                     "--with", "day=2026-11-04"]) == 0  # fmt: skip
    said = json.loads(capsys.readouterr().out)["data"]
    (game,) = [g for g in said["games"] if g["game"] == "9006"]
    assert game["forecast"]["slot"] == "half-hour" and not game["stale"]
    assert cli.main(["app", "--recorded", str(tmp_path / "snap"), "--nba", "2026", "--view",
                     "slate"]) == 2  # fmt: skip
    assert "give one of --nba, --night, --recorded, --watch and --sport" in capsys.readouterr().err


def test_a_stopped_service_is_copied_as_it_lies_with_nothing_made_beside_it(tmp_path,
                                                                           monkeypatch):  # fmt: skip
    """Stopped, a service's ledgers have no log or index beside them. Each is read as it lies,
    and nothing is made beside it; every connection to theirs is one that cannot write."""
    import sqlite3

    night = made(tmp_path)
    night.supply.poll(COPIED)
    seen = _seen(night.records.read(COPIED).season)
    night.close()
    before = {name: _bytes(tmp_path / name) for name in ("live", "follower")}
    assert not any("-shm" in n or "-wal" in n for x in before.values() for n in x)
    asked, connect = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda where, *a, **kw: asked.append(
        str(where)) or connect(where, *a, **kw))  # fmt: skip
    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                      clock=lambda: COPIED)  # fmt: skip
    monkeypatch.setattr(sqlite3, "connect", connect)
    theirs = [x for x in asked if "/snap/" not in x]
    assert len(theirs) == 3 and all(x.startswith("file:") and x.endswith("?immutable=1")
                                    for x in theirs)  # fmt: skip
    assert {name: _bytes(tmp_path / name) for name in ("live", "follower")} == before
    assert _seen(_open(tmp_path / "snap").read(COPIED).season) == seen


def test_every_connection_to_a_running_service_s_ledgers_is_read_only(service, tmp_path,
                                                                     monkeypatch):  # fmt: skip
    import sqlite3

    asked, connect = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda where, *a, **kw: asked.append(
        str(where)) or connect(where, *a, **kw))  # fmt: skip
    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap")
    monkeypatch.setattr(sqlite3, "connect", connect)
    theirs = [x for x in asked if "/snap/" not in x]
    # The follower's ledger is open too: the service reads it.
    assert [x.rsplit("?", 1)[1] for x in theirs] == ["mode=ro"] * 3


def test_what_is_pinned_is_what_was_copied_though_the_service_writes_meanwhile(service, tmp_path,
                                                                              monkeypatch):  # fmt: skip
    copy = recorded._copy

    def written_meanwhile(source, target):
        copy(source, target)
        if source.name == "season.sqlite":  # The service writes once it is copied.
            service.supply.poll(THIRD + HOUR)

    monkeypatch.setattr(recorded, "_copy", written_meanwhile)
    pin = recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap")
    assert pin["watermarks"]["season"] < service.season.watermark
    place = _open(tmp_path / "snap")
    game = {x.id: x for x in place.read(COPIED).season.fixtures}["9006"]
    assert (game.result.home, game.result.away) == (101, 99)


def test_a_ledger_that_cannot_be_copied_as_one_state_is_refused(tmp_path, monkeypatch):
    night = made(tmp_path)
    night.supply.poll(COPIED)
    night.close()
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / "archive.json").write_text((tmp_path / "live" / "archive.json").read_text())
    for name in ("season.sqlite", "identity.sqlite"):
        Ledger(bare / name).close()
    with pytest.raises(Unsupported, match="has nothing in its season ledger yet"):
        recorded.snapshot(bare, tmp_path / "follower", tmp_path / "empty")
    states = iter([(1, 1, (False, False)), (1, 2, (False, False))])
    monkeypatch.setattr(recorded, "_state", lambda source: next(states))
    with pytest.raises(ValueError, match="season.sqlite was written while it was copied"):
        recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "moved")
    assert not (tmp_path / "moved" / "service" / "season.sqlite").exists()
    monkeypatch.undo()
    (tmp_path / "live" / "season.sqlite-wal").write_bytes(b"")
    with pytest.raises(Unsupported, match="has a log without its index"):
        recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "half")


def test_the_schedule_walked_past_a_snapshot_s_pin_is_the_one_copied(service, tmp_path):
    """Asked for the issues due up to eight days after the copy, the issuer reads no record after
    the pin: the schedule as copied gives them, each as known at the pin."""
    recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                      clock=lambda: COPIED)  # fmt: skip
    place = _open(tmp_path / "snap")
    i = Issuer(Application([place], editions=tmp_path / "e"), tmp_path / "e", draws=DRAWS,
               replay=True)  # fmt: skip
    later = COPIED + 8 * 24 * HOUR
    walked = i.owed(COPIED - HOUR, later)
    assert walked == [x for x in i.due(place.end) if COPIED - HOUR <= x.at <= later]
    assert walked and all(x.known for x in walked)
