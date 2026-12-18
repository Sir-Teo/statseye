"""When an issue was there, and for which games: each issue known when it was due stays owed, each
edition is there only once its receipt says so, and every game named is counted once.

The invented league's 15 November has two semifinals, at 6 PM and 6:30 PM in New York (23:00
and 23:30 UTC). Each case tells its throwaway ledger one move of a game, at a time of its own.
"""

import os
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_issue import issuer, run
from test_engine_season_live import HOUR, THIRD, made
from test_engine_season_recorded import COPIED, _open

from statseye.core import Fact, Scope, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import recorded
from statseye.engine.season.issue import Slot
from statseye.engine.season.places import league
from statseye.engine.season.slate import coverage, slate
from statseye.ledger import Ledger

DAY = "2026-11-15"
FIRST, SECOND = "1-4-game-1", "2-3-game-1"
"""The 6 PM semifinal and the 6:30 PM one."""


def _day(tmp_path, move=None, slots=None):
    """An issuer of the league, begun at 1:59 PM UTC, with one game moved where asked: which,
    when it is told, and to what start."""
    path = tmp_path / "four.sqlite"
    place = league(path)
    read = place.read(instant("2026-11-15T12:00:00Z"))
    c = read.season.competition
    if move:
        id, told, starts = move
        f = {x.id: x for x in read.season.fixtures}[id]
        fact = Fact(event_id=f.id, kind="schedule", revision=2, received_at=instant(told),
                    scope=Scope(c.sport, c.key, c.season), source="invented", basis="recorded",
                    value={"participants": list(f.sides), "starts_at": starts,
                           "status": "scheduled", "stage": f.stage, "counts": f.counts})  # fmt: skip
        with Ledger(path) as ledger:
            ledger.append([fact], provenance={"writer": "statseye tests", "simulated": True})
    i, clock = issuer(place, tmp_path / "editions", at="2026-11-15T13:59:00Z", slots=slots)
    i.run()
    return i, clock


def _of_day(i):
    return [r for r in i.issues() if r["for"] == DAY]


def test_a_game_that_becomes_the_first_has_its_own_half_hour_issue(tmp_path):
    """The half-hour issue of 5:30 PM is made for the 6 PM game. At 5:40 PM that game is moved
    to 8 PM, which makes the 6:30 PM game the first: its half-hour issue, due at 6 PM, is
    another issue, and is made."""
    i, clock = _day(tmp_path, (FIRST, "2026-11-15T22:40:00Z", "2026-11-16T01:00:00.000000Z"))
    run(i, clock, "2026-11-15T22:31:00Z")
    t = instant("2026-11-15T23:00:00Z")
    (half,) = [x for x in i.due(t, date.fromisoformat(DAY)) if x.at == t]
    assert (half.slot, half.start) == ("half-hour", instant("2026-11-15T23:30:00Z"))
    told = run(i, clock, "2026-11-15T23:01:00Z")
    assert [(r["slot"], r["due"][11:16], r["games"]) for r in told["issued"]] == [
        ("half-hour", "23:00", [SECOND])]  # fmt: skip
    assert [(r["slot"], r["due"][11:16]) for r in _of_day(i)][-2:] == [
        ("half-hour", "22:30"), ("half-hour", "23:00")]  # fmt: skip


def test_an_issue_due_as_its_game_is_moved_is_not_owed(tmp_path):
    """The 6 PM game is moved to 8 PM by word that comes at 5:30 PM on the dot, when its
    half-hour issue would be due. At its time the schedule had it moved, so that issue is not
    owed; the half-hour issue before the 6:30 PM game, due at 6 PM, is."""
    i, clock = _day(tmp_path, (FIRST, "2026-11-15T22:30:00Z", "2026-11-16T01:00:00.000000Z"))
    run(i, clock, "2026-11-15T22:29:00Z")
    run(i, clock, "2026-11-15T23:01:00Z")
    assert [(r["slot"], r["due"][11:16], r["kind"]) for r in _of_day(i)][-1:] == [
        ("half-hour", "23:00", "issued")]  # fmt: skip
    assert "22:30" not in [r["due"][11:16] for r in _of_day(i)]


def test_an_issue_due_while_nothing_ran_is_missed_though_its_game_moved_since(tmp_path):
    """The issue before the 6:30 PM start is due at 6 PM, while nothing runs. At 6:10 PM the game
    is moved to 8 PM. The run at 6:45 PM walks the schedule as it stood at each change since
    the last, and says the 6 PM issue was missed."""
    i, clock = _day(tmp_path, (SECOND, "2026-11-15T23:10:00Z", "2026-11-16T01:00:00.000000Z"))
    run(i, clock, "2026-11-15T22:31:00Z")
    t = instant("2026-11-15T23:00:00Z")
    assert [x.slot for x in i.due(t, date.fromisoformat(DAY)) if x.at == t] == ["start-1830"]
    told = run(i, clock, "2026-11-15T23:45:00Z")
    (missed,) = told["missed"]
    assert (missed["slot"], missed["due"][11:16], missed["start"][11:16]) == (
        "start-1830", "23:00", "23:30")  # fmt: skip
    assert "nothing ran from its time until 2026-11-15T23:45:00.000000Z" in missed["why"]
    # Named with its day's games as known when it was due, the moved one at its old start.
    assert missed["known"] == {FIRST: "2026-11-15T23:00:00.000000Z",
                               SECOND: "2026-11-15T23:30:00.000000Z"}  # fmt: skip
    assert [r["kind"] for r in _of_day(i) if r["slot"] == "start-1830"] == ["missed"]


def test_an_edition_there_only_after_its_grace_is_missed_however_early_it_was_stamped(
    tmp_path, monkeypatch
):
    """The half-hour issue is due at 5:30 PM, so by 6 PM. Its edition is stamped at 5:59:59 PM,
    and its file is in place only at 6:00:04 PM: it is missed, and kept as made."""
    i, clock = _day(tmp_path, slots=(Slot("half-hour", before=1800),))
    link, linked = os.link, []

    def slow(source, target, **more):
        if Path(target).is_relative_to(i.store.folder / "basketball"):
            clock.at += timedelta(seconds=5)
            linked.append(clock.at)
        return link(source, target, **more)

    monkeypatch.setattr(os, "link", slow)
    told = run(i, clock, "2026-11-15T22:59:59Z")
    assert linked == [instant("2026-11-15T23:00:04Z")] and not told["issued"]
    (missed,) = told["missed"]
    assert missed["late"]["kept"] == "2026-11-15T22:59:59.000000Z"
    assert missed["late"]["available"] == "2026-11-15T23:00:04.000000Z"
    assert "its edition was there only at 2026-11-15T23:00:04.000000Z" in missed["why"]


def test_an_edition_stopped_before_its_receipt_is_there_when_a_later_run_finds_it(
    tmp_path, monkeypatch
):
    """Stopped after its edition is kept and before its receipt: the next run, in time, finds
    it there and says so; one after the grace finds it too late."""
    from statseye.engine.season import issue as module

    for at, kind in (("2026-11-15T22:45:00Z", "issued"), ("2026-11-15T23:05:00Z", "missed")):
        (tmp_path / kind).mkdir()
        i, clock = _day(tmp_path / kind, slots=(Slot("half-hour", before=1800),))
        once = module._once

        def stop(path, record, once=once):
            if path.name.endswith(".there.json"):
                raise KeyboardInterrupt
            once(path, record)

        with monkeypatch.context() as m:
            m.setattr(module, "_once", stop)
            with pytest.raises(KeyboardInterrupt):
                run(i, clock, "2026-11-15T22:31:00Z")
        (r,) = run(i, clock, at)[kind]
        if kind == "issued":
            assert (r["kept"], r["available"], r["proof"]) == (
                "2026-11-15T22:31:00.000000Z", "2026-11-15T22:45:00.000000Z",
                "found by a later run")  # fmt: skip
        else:
            assert r["late"]["available"] == "2026-11-15T23:05:00.000000Z"
            assert "when a later run found it" in r["why"]
        assert [x["kind"] for x in i.issues()] == [kind]


def test_an_edition_there_as_a_game_starts_is_not_before_it(tmp_path):
    """The half-hour issue made at 6 PM on the dot is in time, and there as the 6 PM game
    starts: before the 6:30 PM game, and not before the 6 PM one."""
    i, clock = _day(tmp_path, slots=(Slot("half-hour", before=1800),))
    (r,) = run(i, clock, "2026-11-15T23:00:00Z")["issued"]
    assert r["available"] == "2026-11-15T23:00:00.000000Z"
    games = {g["game"]: g for g in coverage(i.store.folder, "basketball", "four")["games"]}
    assert games[SECOND]["forecast"] and games[SECOND]["there"]
    first = games[FIRST]
    assert first["due"] and not first["there"] and not first["forecast"]
    assert first["gap"] == "no edition was there before it started"
    assert [g["game"] for g in slate(i.store.folder, "basketball", "four", DAY)["games"]
            if g["forecast"]] == [SECOND]  # fmt: skip


def test_a_day_whose_every_issue_was_missed_counts_its_games(tmp_path):
    i, clock = _day(tmp_path)
    run(i, clock, "2026-11-16T00:01:00Z")
    assert [r["kind"] for r in _of_day(i)] == ["missed"] * 4
    report = coverage(i.store.folder, "basketball", "four")
    games = {g["game"]: g for g in report["games"] if g["for"] == DAY}
    assert set(games) == {FIRST, SECOND}
    assert {g["gap"] for g in games.values()} == {"every issue due before it was missed"}
    day = slate(i.store.folder, "basketball", "four", DAY)
    assert [(g["game"], g["forecast"], g["now"]) for g in day["games"]] == [
        (FIRST, None, None), (SECOND, None, None)]  # fmt: skip


def test_a_game_moved_to_the_next_day_is_counted_once_and_named_where_each_edition_had_it(
    tmp_path,
):
    """At noon the 6 PM game is moved to the next day. It is counted once, on the day the
    latest issue gave it, with both days it was named on; the 15th's slate lists it as moved,
    and names for each game only an edition that has it."""
    i, clock = _day(tmp_path, (FIRST, "2026-11-15T17:00:00Z", "2026-11-16T23:00:00.000000Z"))
    for at in ("2026-11-15T14:01:00Z", "2026-11-15T20:31:00Z", "2026-11-15T23:01:00Z"):
        run(i, clock, at)
    day = slate(i.store.folder, "basketball", "four", DAY)
    for g in day["games"]:
        e = i.store.read("basketball", "four", g["now"]["edition"])
        assert g["game"] in {x["id"] for x in e["games"]}, g
    assert [g["game"] for g in day["games"]] == [SECOND]
    (moved,) = day["moved"]
    assert (moved["game"], moved["to"], moved["starts"]) == (
        FIRST, "2026-11-16", "2026-11-16T23:00:00.000000Z")  # fmt: skip
    e = i.store.read("basketball", "four", moved["now"]["edition"])
    assert FIRST in {x["id"] for x in e["games"]} and e["for"] == "2026-11-16"
    run(i, clock, "2026-11-16T14:01:00Z")
    report = coverage(i.store.folder, "basketball", "four")
    (first,) = [g for g in report["games"] if g["game"] == FIRST]
    assert (first["for"], first["days"]) == ("2026-11-16", [DAY, "2026-11-16"])
    # Before its new start, the morning of the 15th named it too, and so did the eve of the 16th.
    assert [(x["for"], x["slot"]) for x in first["reached"]][:3] == [
        (DAY, "morning"), ("2026-11-16", "eve"), ("2026-11-16", "morning")]  # fmt: skip
    assert report["total"]["games"] == len({g["game"] for g in report["games"]})
    assert report["total"]["listings"] == sum(len(g["days"]) for g in report["games"])


def test_a_snapshot_is_never_read_after_its_pin(tmp_path, monkeypatch):
    """A correction comes into the season ledger while it is copied: the snapshot as of its
    pin has the result as it was, and no read later than the pin is made."""
    night = made(tmp_path)
    try:
        assert night.supply.poll(COPIED) > 0
        copy = recorded._copy

        def during(source, target):
            if source.name == "season.sqlite":
                assert night.supply.poll(THIRD + HOUR) > 0
            copy(source, target)

        monkeypatch.setattr(recorded, "_copy", during)
        recorded.snapshot(tmp_path / "live", tmp_path / "follower", tmp_path / "snap",
                          clock=lambda: COPIED)  # fmt: skip
        place = _open(tmp_path / "snap")

        def away(t):
            return next(x.result.away for x in place.read(t).season.fixtures if x.id == "9006")

        assert away(place.end) == 99
        with pytest.raises(Unsupported, match="the snapshot was copied at"):
            away(THIRD + HOUR)
        records = place.records
        assert not records.between(place.end, THIRD + HOUR)
        with pytest.raises(Unsupported, match="the snapshot was copied at"):
            records.arrived(None, (THIRD + HOUR, records.watermarks()))
    finally:
        night.close()


def test_a_game_called_off_after_it_was_named_is_counted_apart_and_listed_as_left(tmp_path):
    """At noon the 6 PM game is called off. The morning issue named it; the three-hours issue
    does not. It is no longer one of the day's games, and is counted apart, with the issue
    that left it out."""
    i, clock = _day(tmp_path)
    read = i.app.places[("basketball", "four")].read(instant("2026-11-15T12:00:00Z"))
    f, c = {x.id: x for x in read.season.fixtures}[FIRST], read.season.competition
    fact = Fact(event_id=f.id, kind="schedule", revision=2,
                received_at=instant("2026-11-15T17:00:00Z"), scope=Scope(c.sport, c.key, c.season),
                source="invented", basis="recorded",
                value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                       "status": "cancelled", "stage": f.stage, "counts": f.counts})  # fmt: skip
    with Ledger(tmp_path / "four.sqlite") as ledger:
        ledger.append([fact], provenance={"writer": "statseye tests", "simulated": True})
    for at in ("2026-11-15T14:01:00Z", "2026-11-15T20:31:00Z"):
        run(i, clock, at)
    report = coverage(i.store.folder, "basketball", "four")
    games = {g["game"]: g for g in report["games"]}
    assert not games[FIRST]["listed"] and games[SECOND]["listed"]
    assert games[FIRST]["left"] == {"slot": "three-hours", "due": "2026-11-15T20:30:00.000000Z"}
    assert report["total"]["named once and since on no day"] == 1
    assert report["total"]["games"] == len(games) - 1
    day = slate(i.store.folder, "basketball", "four", DAY)
    assert [g["game"] for g in day["games"]] == [SECOND]
    (left,) = day["moved"]
    assert (left["game"], left["to"], left["left"]["slot"]) == (FIRST, None, "three-hours")


def test_a_replay_says_its_editions_were_there_at_its_own_times(tmp_path):
    """Replayed, each edition is taken as there at the time its run is as of, and the views say
    they are replayed."""
    place = league(tmp_path / "four.sqlite")
    i, clock = issuer(place, tmp_path / "editions", at="2026-11-20T12:00:00Z", replay=True,
                      slots=(Slot("half-hour", before=1800),))  # fmt: skip
    i.run("2026-11-15T13:59:00Z")
    (r,) = i.run("2026-11-15T22:40:00Z")["issued"]
    assert r["noticed"] == "2026-11-15T22:40:00.000000Z" and r["available"] > r["noticed"]
    report = coverage(i.store.folder, "basketball", "four")
    assert report["delivery"] == "replayed"
    games = {g["game"]: g for g in report["games"]}
    assert [x["delivered"] for x in games[FIRST]["reached"]] == ["2026-11-15T22:40:00.000000Z"]
    assert games[FIRST]["forecast"]
    day = slate(i.store.folder, "basketball", "four", DAY)
    assert day["delivery"] == "replayed"
    assert day["games"][0]["forecast"]["delivered"] == "2026-11-15T22:40:00.000000Z"
