"""Editions issued on a fixed schedule: each made as of its time, kept whole, and every issue
accounted for, issued or missed, with nothing made later passed off as issued then."""

import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("numpy")

from statseye.core import instant, stamp
from statseye.engine.season import issue as module
from statseye.engine.season.application import Application
from statseye.engine.season.edition import Editions, edition
from statseye.engine.season.issue import GRACE, SLOTS, Issuer, Slot, issues
from statseye.engine.season.places import doubting, league

DRAWS = 400
START = "2026-11-04T12:00:00Z"
"""Before the morning issue of the 4th, at 9 AM in New York: 14:00 UTC."""
MORNING, WEEK = "2026-11-04T14:00:00.000000Z", "2026-11-04T14:00:00.000000Z"


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("issue") / "four.sqlite")


class Clock:
    """The time an edition is kept: set by the test, as a service's own clock would be."""

    def __init__(self, at):
        self.at = instant(at)

    def __call__(self):
        return self.at


def issuer(place, folder, at=START, **more):
    clock = Clock(at)
    app = Application([place], editions=folder)
    return Issuer(app, folder, draws=DRAWS, clock=clock, **more), clock


def run(issuer, clock, at):
    clock.at = instant(at)
    return issuer.run(clock.at)


# The schedule.


def test_each_day_with_games_is_issued_at_its_five_times(place, tmp_path):
    i, _ = issuer(place, tmp_path)
    due = [(d.isoformat(), s, stamp(at)) for d, s, at, *_ in i.due(instant(START))]
    of_4th = [x for x in due if x[0] == "2026-11-04"]
    # 9 AM and 6 PM in New York, and three hours and half an hour before its 23:00 UTC games.
    # Half an hour before its one start is the half-hour issue: there is no other.
    assert of_4th == [
        ("2026-11-04", "week", "2026-10-28T13:00:00.000000Z"),
        ("2026-11-04", "eve", "2026-11-03T23:00:00.000000Z"),
        ("2026-11-04", "morning", MORNING),
        ("2026-11-04", "three-hours", "2026-11-04T20:00:00.000000Z"),
        ("2026-11-04", "half-hour", "2026-11-04T22:30:00.000000Z"),
    ]
    assert [x[2] for x in due] == sorted(x[2] for x in due)
    # The 15th has games at 6 PM and 6:30 PM, listed the day before: half an hour before the
    # second is one more.
    of_15th = i.due(instant("2026-11-15T12:00:00Z"), date(2026, 11, 15))
    assert [(x.slot, stamp(x.at)) for x in of_15th][-2:] == [
        ("half-hour", "2026-11-15T22:30:00.000000Z"),
        ("start-1830", "2026-11-15T23:00:00.000000Z"),
    ]
    with pytest.raises(ValueError, match="one of them"):
        Slot("both", days=1, clock="09:00", before=60)
    with pytest.raises(ValueError, match="before the first game"):
        Slot("after", before=-60)
    with pytest.raises(ValueError, match="letters, digits and dashes"):
        Slot("../up", before=60)
    with pytest.raises(ValueError, match="a name of its own"):
        Issuer(Application([place]), tmp_path, slots=(SLOTS[0], SLOTS[0]))


def test_the_schedule_is_fixed_when_it_begins(place, tmp_path):
    i, clock = issuer(place, tmp_path)
    told = run(i, clock, START)
    assert told["issued"] == told["missed"] == [] and told["next"] == {
        "for": "2026-11-04", "slot": "morning", "due": MORNING}  # fmt: skip
    assert json.loads((i.root / "schedule.json").read_text())["started"] == stamp(START)
    other = Issuer(Application([place], editions=tmp_path), tmp_path, draws=200,
                   clock=Clock(instant(START) + timedelta(hours=3)))  # fmt: skip
    with pytest.raises(ValueError, match="issues on another schedule, begun 2026-11-04T12"):
        other.run()
    # What was due before it began is not on it.
    assert not list(i.root.glob("2026-11-0[0-3]/*.json"))


# Issuing.


def test_each_issue_is_made_as_of_its_time_kept_whole_and_said(place, tmp_path):
    from statseye.engine.version import running

    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    told = run(i, clock, "2026-11-04T14:05:00Z")
    assert [(r["for"], r["slot"]) for r in told["issued"]] == [
        ("2026-11-04", "morning"), ("2026-11-11", "week")]  # fmt: skip
    r = told["issued"][0]
    e = Editions(tmp_path).read("basketball", "four", r["edition"])
    made = edition(Application([place]), cutoff=MORNING, draws=DRAWS, day="2026-11-04")
    assert e["id"] == made["id"] and e["as_of"] == r["as_of"] == r["due"] == MORNING
    assert r["kept"] == r["noticed"] == "2026-11-04T14:05:00.000000Z" and not r["rebuilt"]
    assert r["file"] == f"basketball/four/2026-11-04/20261104T140000000000Z-{e['id']}.json"
    assert r["selection"] == e["selection"] and r["simulation"] == e["simulation"]
    assert r["watermarks"] == e["confidence"]["fresh"]["watermarks"]
    assert r["season"] == "2027" and r["provider"] == "attacks" and r["why"] is None
    assert r["code"]["code"] == running()["code"]
    # Every game of the day is accounted for, and the next edition is compared with this one.
    assert sum(e["accounted"].values()) == len(e["games"]) > 0
    later = run(i, clock, "2026-11-04T20:01:00Z")["issued"][0]
    assert Editions(tmp_path).read("basketball", "four", later["edition"])["changes"][
        "edition"] == e["id"]  # fmt: skip
    # Asked again, nothing is made again.
    assert run(i, clock, "2026-11-04T20:02:00Z")["issued"] == []
    assert [x["slot"] for x in i.issues()] == ["morning", "week", "three-hours"]


def test_an_issue_made_a_little_late_is_the_one_made_on_time(place, tmp_path):
    """It is made as of its time, from what was on record then, however late in its grace."""
    one, two = issuer(place, tmp_path / "one"), issuer(place, tmp_path / "two")
    for (i, clock), late in ((one, 1), (two, 29)):
        run(i, clock, START)
        told = run(i, clock, instant(MORNING) + timedelta(minutes=late))
        assert [r["slot"] for r in told["issued"]] == ["morning", "week"]
    ids = [[r["edition"] for r in i.issues()] for i, _ in (one, two)]
    assert ids[0] == ids[1]


def test_an_issue_of_another_forecast_is_not_compared_with_one_of_the_default(place, tmp_path):
    from statseye.engine.season.slate import slate

    made = []
    for places, at in (([place], START), ([place], MORNING),
                       (doubting([place]), "2026-11-04T20:00:00Z"),
                       (doubting([place]), "2026-11-04T22:30:00Z")):  # fmt: skip
        clock = Clock(at)
        i = Issuer(Application(places, editions=tmp_path), tmp_path, draws=DRAWS, clock=clock)
        made += [r for r in run(i, clock, at)["issued"] if r["for"] == "2026-11-04"]
    morning, three, half = (i.store.read("basketball", "four", r["edition"]) for r in made)
    assert "forecast" not in morning and three["forecast"] == half["forecast"] == "doubted"
    assert three["changes"]["edition"] is None and half["changes"]["edition"] == three["id"]
    # Every record still reads back, and the last forecast before the start says whose it is.
    assert [r["edition"] for r in i.issues() if r["for"] == "2026-11-04"
            and r["kind"] == "issued"] == [e["id"] for e in (morning, three, half)]  # fmt: skip
    for until, by in ((MORNING, None), (None, "doubted")):
        told = slate(tmp_path, "basketball", "four", "2026-11-04", until and instant(until))
        assert {g["forecast"].get("by") for g in told["games"]} == {by}


def test_an_issue_is_made_once_it_is_due_and_not_before(place, tmp_path):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    early = run(i, clock, instant(MORNING) - timedelta(seconds=30))
    assert early["issued"] == [] and early["next"]["due"] == MORNING
    assert [r["slot"] for r in run(i, clock, MORNING)["issued"]] == ["morning", "week"]


def test_the_first_game_of_a_day_sets_its_last_issues_and_one_called_off_none(place, tmp_path):
    from dataclasses import replace

    i, _ = issuer(place, tmp_path)
    place = i.app.places[("basketball", "four")]
    read = place.read(instant(START))
    fixtures = {x.id: x for x in read.season.fixtures}
    one, two = fixtures["game-12-1"], fixtures["game-12-2"]
    assert one.starts == two.starts  # The two games of a day, at one time: one is moved earlier.
    early = replace(one, starts=one.starts - timedelta(hours=4))
    off = [replace(x, status="canceled") for x in read.season.fixtures
           if x.starts and x.starts.date().isoformat() == "2026-11-04"]  # fmt: skip
    moved = {**fixtures, early.id: early, **{x.id: x for x in off}}
    season = replace(read.season, fixtures=tuple(moved.values()))
    i.app.places[("basketball", "four")] = Place(place, replace(read, season=season))
    due = {(d.isoformat(), s): stamp(at) for d, s, at, *_ in i.due(instant(START))}
    day = early.starts.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    assert due[(day, "three-hours")] == stamp(early.starts - timedelta(hours=3))
    assert due[(day, "half-hour")] == stamp(early.starts - timedelta(minutes=30))
    assert not [k for k in due if k[0] == "2026-11-04"]


def test_one_that_does_not_read_back_whole_is_not_said_to_be_issued(place, tmp_path, monkeypatch):
    from statseye.engine.season.edition import _id

    i, clock = issuer(place, tmp_path / "one")
    run(i, clock, START)
    at = Editions.at

    def changed(self, path):
        record = at(self, path)
        return record | {"edition": record["edition"] | {"why": "changed on the way back"}}

    monkeypatch.setattr(Editions, "at", changed)
    told = run(i, clock, "2026-11-04T14:01:00Z")
    assert "does not read back as the edition made" in told["failed"][0]["why"]
    monkeypatch.setattr(Editions, "at", at)
    made = edition

    def short(app, s, **more):
        e = made(app, s, **more)
        e = e | {"games": e["games"][1:]}
        return e | {"id": _id(e)}

    monkeypatch.setattr(module, "edition", short)
    i, clock = issuer(place, tmp_path / "two")
    run(i, clock, START)
    told = run(i, clock, "2026-11-04T14:02:00Z")
    assert "does not account for every game of 2026-11-04" in told["failed"][0]["why"]
    # Kept, it is read back on the next try, and still not said to be issued.
    assert "does not account" in run(i, clock, "2026-11-04T14:03:00Z")["failed"][0]["why"]
    assert not list(i.root.glob("2026-11-04/*.json"))


def test_a_folder_kept_by_an_earlier_version_is_refused(place, tmp_path):
    """Issues kept otherwise, each by its slot alone, are not read or added to."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    path = i.root / "schedule.json"
    held = json.loads(path.read_text())
    path.write_text(json.dumps({k: v for k, v in held.items() if k != "format"}))
    with pytest.raises(ValueError, match="was kept by an earlier version"):
        run(i, clock, "2026-11-04T14:05:00Z")
    assert not list(i.root.glob("2026-11-04/*.json"))


def test_a_record_is_written_once_whole_and_never_over_another(tmp_path):
    path = tmp_path / "one" / "morning.json"
    module._once(path, {"kind": "missed"})
    module._once(path, {"kind": "missed"})
    with pytest.raises(ValueError, match="holds another record"):
        module._once(path, {"kind": "issued"})
    assert json.loads(path.read_text()) == {"kind": "missed"}
    assert [p.name for p in path.parent.iterdir()] == ["morning.json"]


class Place:
    """A place whose records read as given, whatever the time."""

    def __init__(self, place, read):
        self.place, self.given = place, read

    def __getattr__(self, name):
        return getattr(self.place, name)

    def read(self, cutoff, watermarks=None):
        return self.given


# What was not issued.


def test_downtime_leaves_a_missed_record_and_nothing_made_as_if_then(place, tmp_path):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    run(i, clock, "2026-11-04T22:31:00Z")  # Down from 22:31 on the 4th to 15:00 on the 6th.
    told = run(i, clock, "2026-11-06T15:00:00Z")
    assert told["issued"] == [] and [(r["for"], r["slot"]) for r in told["missed"]] == [
        ("2026-11-13", "week")]  # fmt: skip
    r = told["missed"][0]
    assert r["edition"] is None and r["due"] == "2026-11-06T14:00:00.000000Z"
    assert r["why"] == (
        "not issued within 30 minutes of its time, as nothing ran from its time until "
        "2026-11-06T15:00:00.000000Z: it last ran at 2026-11-04T22:31:00.000000Z. One made now "
        "from what was known then would be a reconstruction, not issued then"
    )
    assert not [x for x in Editions(tmp_path).all("basketball", "four", "2026-11-13")
                if x["as_of"] == r["due"]]  # fmt: skip
    # Missed once, it stays missed: nothing is made for it later.
    assert run(i, clock, "2026-11-06T16:00:00Z")["missed"] == []
    assert [x["kind"] for x in i.issues() if x["for"] == "2026-11-13"] == ["missed"]


def test_one_that_fails_is_tried_again_while_in_time(place, tmp_path, monkeypatch):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    keep = Editions.keep

    def broken(self, e, **more):
        raise OSError("the disk is full")

    monkeypatch.setattr(Editions, "keep", broken)
    told = run(i, clock, "2026-11-04T14:01:00Z")
    assert told["issued"] == [] and [f["slot"] for f in told["failed"]] == ["morning", "week"]
    assert told["failed"][0]["why"] == "OSError: the disk is full"
    assert not list(i.root.glob("2026-11-04/*.json")) and not Editions(tmp_path).all(
        "basketball", "four")  # fmt: skip
    monkeypatch.setattr(Editions, "keep", keep)
    told = run(i, clock, "2026-11-04T14:20:00Z")
    assert [r["slot"] for r in told["issued"]] == ["morning", "week"]
    assert told["issued"][0]["kept"] == "2026-11-04T14:20:00.000000Z"


def test_every_failure_while_in_time_is_said_when_it_is_missed(place, tmp_path, monkeypatch):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    monkeypatch.setattr(module, "edition", lambda *a, **k: 1 / 0)
    assert run(i, clock, "2026-11-04T14:01:00Z")["failed"]
    told = run(i, clock, "2026-11-04T14:45:00Z")
    assert [r["slot"] for r in told["missed"]] == ["morning", "week"]
    assert "as every try while it was in time failed" in told["missed"][0]["why"]


def test_a_run_stopped_after_keeping_says_so_the_next_time(place, tmp_path, monkeypatch):
    """Kept, but stopped before it could say so: the next run reads back the edition kept,
    even after its grace, with the time it was kept."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    once = module._once

    def stop(path, record):
        if record.get("kind") == "issued":
            raise KeyboardInterrupt
        once(path, record)

    monkeypatch.setattr(module, "_once", stop)
    with pytest.raises(KeyboardInterrupt):
        run(i, clock, "2026-11-04T14:03:00Z")
    monkeypatch.setattr(module, "_once", once)
    assert len(Editions(tmp_path).all("basketball", "four", "2026-11-04")) == 1
    told = run(i, clock, "2026-11-04T16:00:00Z")
    assert [r["slot"] for r in told["issued"]] == ["morning"]
    assert [r["slot"] for r in told["missed"]] == ["week"]
    assert told["issued"][0]["kept"] == "2026-11-04T14:03:00.000000Z"
    assert told["issued"][0]["noticed"] == "2026-11-04T16:00:00.000000Z"
    # A half-written record is never read: only whole files have the name.
    assert not list(i.root.glob("**/*.part"))


# After it was issued.


def test_a_result_told_otherwise_later_changes_no_edition_issued_before(place, tmp_path):
    """The invented league has game-04-1 as 113–134 from the 28th, and as 134–113 a day later.
    The eve of the 29th was issued between the two."""
    i, clock = issuer(place, tmp_path, at="2026-10-28T12:00:00Z")
    run(i, clock, "2026-10-28T12:00:00Z")
    eve = run(i, clock, "2026-10-28T22:01:00Z")["issued"]
    assert [(r["for"], r["slot"]) for r in eve] == [("2026-10-29", "eve")]
    e = Editions(tmp_path).read("basketball", "four", eve[0]["edition"])
    run(i, clock, "2026-10-30T12:00:00Z")
    assert Editions(tmp_path).read("basketball", "four", eve[0]["edition"]) == e
    assert [r["edition"] for r in i.issues() if r["slot"] == "eve"][0] == e["id"]
    # Made again now, as of the same time, it is the same: what was known then is kept.
    again = edition(Application([place]), cutoff=eve[0]["due"], draws=DRAWS, day="2026-10-29")
    assert again["id"] == e["id"]
    later = edition(Application([place]), cutoff="2026-10-30T12:00:00Z", draws=DRAWS,
                    day="2026-10-29")  # fmt: skip
    assert later["id"] != e["id"]


def test_a_replay_keeps_each_edition_at_the_time_it_is_written(place, tmp_path):
    """Run as of a time gone by, with the clock of now: each edition is a reconstruction, and
    says so, kept in a folder of its own, apart from what is published."""
    i = Issuer(Application([place], editions=tmp_path), tmp_path, draws=DRAWS, replay=True)
    i.run(START)
    (r, _) = i.run("2026-11-04T14:05:00Z")["issued"]
    assert r["rebuilt"] and r["replay"] and instant(r["kept"]) > datetime(2026, 12, 1, tzinfo=UTC)
    assert r["noticed"] == "2026-11-04T14:05:00.000000Z"
    assert i.root == tmp_path / "replay" / "issues" / "basketball" / "four"
    assert [x["edition"] for x in i.issues()] == [r["edition"], _["edition"]]
    # As of a time, what the replay had come to by then, by its own clock.
    later = i.run("2026-11-04T22:31:00Z")
    assert [x["slot"] for x in later["missed"] + later["issued"]] == ["three-hours", "half-hour"]
    as_of = [x["slot"] for x in i.issues(instant("2026-11-04T14:05:00Z"))]
    assert as_of == ["morning", "week"] and i.issues(instant("2026-11-04T14:04:59Z")) == []
    assert len(i.issues(instant("2026-11-04T22:31:00Z"))) == 4
    # Nothing of it is among what is published.
    assert issues(tmp_path, "basketball", "four") == []
    assert Editions(tmp_path).all("basketball", "four") == []


# Following, and what is served.


def test_it_follows_the_clock_to_each_issue(place, tmp_path):
    i, clock = issuer(place, tmp_path)
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock.at += timedelta(seconds=seconds)

    i.follow(until=instant("2026-11-04T23:00:00Z"), every=6 * 3600, sleep=sleep)
    # From noon: to each issue as it comes due, and never more than six hours.
    assert slept == [7200, 6 * 3600, 9000, 6 * 3600]
    assert [(r["slot"], r["kept"]) for r in i.issues()] == [
        ("morning", MORNING), ("week", WEEK),
        ("three-hours", "2026-11-04T20:00:00.000000Z"),
        ("half-hour", "2026-11-04T22:30:00.000000Z"),
    ]  # fmt: skip


def test_what_became_of_each_issue_is_served_up_to_the_cutoff(place, tmp_path):
    from test_engine_season_edition import _page

    from statseye.engine.season import views
    from statseye.engine.season.server import respond

    i, clock = issuer(place, tmp_path)
    for at in (START, "2026-11-04T14:05:00Z", "2026-11-04T20:01:00Z", "2026-11-06T15:00:00Z"):
        run(i, clock, at)
    app = i.app
    s = app.select({"cutoff": "2026-11-05T00:00:00Z", "draws": DRAWS})
    told = views.issued(app, s)
    # The half-hour issue was missed by then, but found missed only on the 6th: as of the 5th,
    # nothing was said of it, and what was found later is not said as of before.
    assert [(r["slot"], r["kind"]) for r in told["issues"]] == [
        ("morning", "issued"), ("week", "issued"), ("three-hours", "issued")]  # fmt: skip
    found = instant("2026-11-06T15:00:00Z")
    for at, seen in ((found - timedelta(microseconds=1), False), (found, True)):
        slots = [r["slot"] for r in issues(tmp_path, "basketball", "four", at)]
        assert ("half-hour" in slots) is seen
    # As of 14:02, the morning's was not kept yet, and in its grace it was not missed either.
    assert issues(tmp_path, "basketball", "four", instant("2026-11-04T14:02:00Z")) == []
    assert [r["slot"] for r in issues(tmp_path, "basketball", "four",
                                      instant("2026-11-04T14:05:00Z"))] == ["morning", "week"]  # fmt: skip
    assert told["issues"] == issues(tmp_path, "basketball", "four", s.cutoff)
    asked = {"cutoff": "2026-11-05T00:00:00Z", "draws": DRAWS}
    status, _, body = respond(app, "/api/issued", {"s": json.dumps(asked)})
    assert status == 200 and json.loads(body)["data"] == json.loads(json.dumps(told))
    assert views.issued(Application([place]), s)["why"] == "no folder of editions was given"
    later = app.select({"cutoff": "2026-11-06T16:00:00Z", "draws": DRAWS})
    every = views.issued(app, later)
    assert [r["kind"] for r in every["issues"]][-1] == "missed"
    kept = views.editions(app, later)
    shown = _page("return JSON.stringify(text({kids:await tomorrow()}));",
                  views.edition(app, later), tmp_path, kept["kept"], None, every)  # fmt: skip
    assert "Issued on schedule" in shown and "three hours" in shown
    assert "Issued, there by 2026-11-04T14:05:00.000000Z" in shown
    assert "Not issued within 30 minutes" in shown


def test_the_command_replays_a_span_and_each_edition_is_a_reconstruction(tmp_path, capsys):
    from statseye.engine.season.__main__ import main

    folder = tmp_path / "editions"
    assert main(["issue", "--sport", "basketball", "--editions", str(folder), "--draws",
                 str(DRAWS), "--at", START, "--until", "2026-11-04T15:00:00Z", "--every",
                 "60"]) == 0  # fmt: skip
    runs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["now"] for r in runs] == [stamp(START), "2026-11-04T13:00:00.000000Z",
                                        "2026-11-04T14:00:00.000000Z",
                                        "2026-11-04T15:00:00.000000Z"]  # fmt: skip
    assert [x["slot"] for x in runs[2]["issued"]] == ["morning", "week"]
    assert all(x["rebuilt"] for x in runs[2]["issued"])
    assert main(["issue", "--editions", str(folder), "--until", START]) == 2
    assert "give one of --nba, --night, --recorded and --sport" in capsys.readouterr().err
    assert main(["issue", "--sport", "basketball", "--editions", str(folder), "--until",
                 START]) == 2  # fmt: skip
    assert "--until goes with --at" in capsys.readouterr().err


def test_grace_is_less_than_what_makes_an_edition_rebuilt():
    from statseye.engine.season.edition import LATE

    assert GRACE < LATE


# What was issued, when, and by which code: each issue can say what was known, when its edition
# was begun, made and kept, and by which code, and nothing later is said as of before.

AFTER = "2026-11-04T16:00:00Z"
END = instant(MORNING) + GRACE
TINY = timedelta(microseconds=1)


def _slow(clock, by):
    """An edition that takes a time to make, by the issuer's clock."""

    def slow(*args, **more):
        made = edition(*args, **more)
        clock.at += by
        return made

    return slow


@pytest.mark.parametrize(
    "took, issued", [(timedelta(seconds=1), True), (timedelta(seconds=1) + TINY, False)]
)
def test_an_issue_is_issued_only_where_its_edition_is_kept_by_its_time(
    place, tmp_path, monkeypatch, took, issued
):
    """Begun a second before its time is over: kept on the dot it is issued, kept a microsecond
    later it is missed, and the edition kept late stays kept, named, as made and not as
    issued."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    clock.at = END - timedelta(seconds=1)
    monkeypatch.setattr(module, "edition", _slow(clock, took))
    told = i.run()
    morning = [r for r in told["issued"] + told["missed"] if r["slot"] == "morning"][0]
    assert (morning["kind"] == "issued") is issued
    # The week's issue is come to only once the morning's was made. Come to on the dot of its
    # time, it is tried, and kept late; a microsecond after, it is not tried at all.
    (week,) = [r for r in told["missed"] if r["slot"] == "week"]
    # Said as of when its record was written, not when the run came to it.
    written = instant(morning["written"])
    assert instant(morning["noticed"]) == END - timedelta(seconds=1) < written
    assert "morning" not in [r["slot"] for r in i.issues(written - TINY)]
    assert "morning" in [r["slot"] for r in i.issues(written)]
    reached = END - timedelta(seconds=1) + took
    if reached == END:
        assert week["late"]["kept"] == stamp(END + took)
    else:
        assert week["late"] is None and week["why"].startswith(
            "not issued within 30 minutes of its time, as the run from "
            f"{stamp(END - timedelta(seconds=1))} came to it only at {stamp(reached)}."
        )
    if issued:
        assert morning["kept"] == stamp(END) and morning["begun"] == stamp(
            END - timedelta(seconds=1)
        )
        return
    kept = stamp(END - timedelta(seconds=1) + took)
    assert morning["edition"] is None and morning["late"]["kept"] == kept
    assert (
        f"as its edition was there only at {kept}: it is kept, as made, but not as issued"
        in (morning["why"])
    )
    (late,) = Editions(tmp_path).all("basketball", "four", "2026-11-04")
    assert late["id"] == morning["late"]["edition"] and late["kept"] == kept
    assert [r["kind"] for r in i.issues()] == ["missed", "missed"]


@pytest.mark.parametrize("late, tried", [(timedelta(0), True), (TINY, False)])
def test_an_issue_is_begun_only_while_it_is_in_time(place, tmp_path, late, tried):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    told = run(i, clock, END + late)
    assert [r["slot"] for r in told["issued" if tried else "missed"]] == ["morning", "week"]
    assert bool(list(i.root.glob("tries/*/*/*.begun.json"))) is tried


@pytest.mark.parametrize("by", ["14:10", "14:45"])
def test_an_edition_kept_by_hand_is_not_issued(place, tmp_path, by):
    """Kept by hand, in time or late, as of the issue's time: no try of the issuer's made it,
    so it is not issued, and the issue is missed once its time is over. The file is left as it
    was kept."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    e = edition(i.app, cutoff=MORNING, draws=DRAWS, day="2026-11-04")
    path = i.store.keep(e, now=instant(f"2026-11-04T{by}:00Z"))
    held = path.read_bytes()
    told = run(i, clock, AFTER)
    assert told["issued"] == [] and [r["slot"] for r in told["missed"]] == ["morning", "week"]
    assert "nothing ran from its time until 2026-11-04T16:00:00.000000Z" in told["missed"][0]["why"]
    assert path.read_bytes() == held


def test_an_issuer_that_publishes_runs_only_at_the_time_of_its_clock(place, tmp_path):
    """Asked to run as of a time to come, or gone by, it refuses, and writes nothing: what is
    published is never kept before the time it is as of, nor long after it."""
    i, clock = issuer(place, tmp_path)
    for at in (MORNING, "2026-11-04T11:59:58Z"):
        with pytest.raises(ValueError, match="runs at the time of its clock"):
            i.run(at)
    assert not tmp_path.joinpath("issues").exists() and not list(tmp_path.glob("basketball"))
    assert run(i, clock, START)["issued"] == []  # Its own time, give or take ``SKEW``, is fine.
    i.run(instant(START) + module.SKEW)
    replay = Issuer(i.app, tmp_path, draws=DRAWS, clock=Clock(START), replay=True)
    with pytest.raises(ValueError, match="still to come at 2026-11-04T12:00:00.000000Z"):
        replay.run(instant(START) + TINY)
    with pytest.raises(ValueError, match="as of a time it is given"):
        replay.run()
    with pytest.raises(ValueError, match="not by the clock"):
        replay.follow()
    # Published and replayed issues are on schedules of their own: neither is the other's.
    assert replay.root != i.root and replay.store.folder == tmp_path / "replay"


def test_what_is_said_as_of_a_time_is_never_changed_by_what_is_written_later(
    place, tmp_path, monkeypatch
):
    """As of 14:31 nothing had been said of the morning's issue, though it was due at 14:00.
    Said later, missed or finished after a stop, it is said from the time it was written."""
    from statseye.engine.season import views

    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    once = module._once

    def stop(path, record):
        if record.get("kind") == "issued":
            raise KeyboardInterrupt
        once(path, record)

    with monkeypatch.context() as m:
        m.setattr(module, "_once", stop)
        with pytest.raises(KeyboardInterrupt):
            run(i, clock, "2026-11-04T14:03:00Z")
    asked = [i.app.select({"cutoff": at, "draws": DRAWS})
             for at in ("2026-11-04T14:31:00Z", stamp(instant(AFTER) - TINY), AFTER)]  # fmt: skip
    before = [views.issued(i.app, s) for s in asked]
    told = run(i, clock, AFTER)
    assert [r["slot"] for r in told["issued"]] == ["morning"]
    assert [r["slot"] for r in told["missed"]] == ["week"]
    after = [views.issued(i.app, s) for s in asked]
    assert after[:2] == before[:2] and before[0]["issues"] == []
    kinds = {r["slot"]: (r["kind"], r.get("kept"), r["written"]) for r in after[2]["issues"]}
    assert kinds == {
        "morning": ("issued", "2026-11-04T14:03:00.000000Z", "2026-11-04T16:00:00.000000Z"),
        "week": ("missed", None, "2026-11-04T16:00:00.000000Z"),
    }


def test_one_finished_after_a_stop_keeps_the_code_and_times_of_its_try(
    place, tmp_path, monkeypatch
):
    from statseye.engine import version

    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    once = module._once

    def stop(path, record):
        if record.get("kind") == "issued":
            raise KeyboardInterrupt
        once(path, record)

    with monkeypatch.context() as m:
        m.setattr(module, "_once", stop)
        with pytest.raises(KeyboardInterrupt):
            run(i, clock, "2026-11-04T14:03:00Z")
    (saved,) = i.store.all("basketball", "four", "2026-11-04")
    after = saved["code"] | {"code": "after-a-new-version"}
    monkeypatch.setattr(version, "running", lambda: after)
    (r,) = run(i, clock, AFTER)["issued"]
    assert r["edition"] == saved["id"] and r["code"] == saved["code"] != after
    assert r["recorded_by"] == after
    assert r["begun"] == r["made"] == r["kept"] == "2026-11-04T14:03:00.000000Z"
    assert r["noticed"] == r["written"] == "2026-11-04T16:00:00.000000Z"
    assert [x["edition"] for x in i.issues() if x["kind"] == "issued"] == [saved["id"]]


def _tamper(record, week):
    yield "its edition is not its edition's", record | {"edition": week["edition"]}
    yield "kept", record | {"kept": "2026-11-04T14:06:00.000000Z"}
    yield "code", record | {"code": record["code"] | {"code": "another"}}
    yield "simulation", record | {"simulation": week["simulation"] + "x"}
    yield "watermarks", record | {"watermarks": None}
    yield "its edition is not its edition's", record | {"file": week["file"]}
    # Come to in time, and said to be issued before its edition was there.
    yield "before it was said to be issued", record | {"written": "2026-11-04T14:04:59.500000Z"}
    yield "day, time and slot", record | {"slot": "eve"}
    yield "day, time and slot", record | {"due": "2026-11-04T14:00:00.000001Z"}
    yield "no receipt", record | {"available": "2026-11-04T14:05:00.000001Z"}
    yield "no receipt", record | {"proof": "found by a later run"}
    yield "not one of its day's games", record | {"known": {}}
    yield "not its edition's", record | {"known": record["known"] | {"game-x": record["due"]}}
    yield "made", record | {"made": "2026-11-04T14:04:00.000000Z"}
    yield "neither", record | {"kind": "said"}
    yield "lacks", {k: v for k, v in record.items() if k != "selection"}
    yield "replay", record | {"replay": True, "rebuilt": True}
    yield "come to between", record | {"noticed": "2026-11-04T13:59:59.000000Z"}
    yield "come to between", record | {"noticed": "2026-11-04T14:05:02.000000Z"}
    missed = {k: record[k] for k in ("for", "slot", "due", "noticed", "written", "start",
                                     "known")}  # fmt: skip
    missed |= {"kind": "missed", "replay": False, "edition": None, "late": None, "why": "."}
    yield "written before it was due", missed | {"written": "2026-11-04T13:59:00.000000Z"}
    # Named as there too late, an edition there in time.
    late = {k: record[k] for k in ("edition", "file", "kept", "available")}
    yield "there too late is not that", missed | {"late": late}


def _at(i, day: str, slot: str) -> Path:
    """The file of the one issue of a slot of a day."""
    (path,) = (i.root / day).glob(f"*-{slot}.json")
    return path


@pytest.mark.parametrize("case", range(21))
def test_a_record_must_agree_with_its_edition_try_and_file(place, tmp_path, case):
    from statseye.engine.season import views

    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    morning, week = run(i, clock, "2026-11-04T14:05:00Z")["issued"]
    path = _at(i, "2026-11-04", "morning")
    held = path.read_text()
    what, changed = list(_tamper(morning, week))[case]
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match=f"{path} is not a record of an issue as it was written"):
        i.issues()
    with pytest.raises(ValueError, match=what):
        i.issues()
    said = views.issued(i.app, i.app.select({"cutoff": AFTER, "draws": DRAWS}))
    assert said["issues"] is None and str(path) in said["why"]
    path.write_text(held)
    assert [r["slot"] for r in i.issues()] == ["morning", "week"]


def test_a_record_copied_to_another_issue_is_refused(place, tmp_path):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    morning, _ = run(i, clock, "2026-11-04T14:05:00Z")["issued"]
    copied = _at(i, "2026-11-04", "morning").with_name("20261103T230000000000Z-eve.json")
    copied.write_text(json.dumps(morning))
    with pytest.raises(ValueError, match="its day, time and slot are not those of its file"):
        i.issues()


def test_a_broken_file_stops_only_its_own_issue_and_is_never_written_over(place, tmp_path):
    """The morning's edition is broken where it is to be kept: the morning's issue fails, by
    that file, on every run, and the week's is issued. A broken edition of an earlier issue is
    passed over when the next is compared with it."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    e = edition(i.app, cutoff=MORNING, draws=DRAWS, day="2026-11-04")
    path = i.store.keep(e, now=instant(MORNING))
    path.write_text("{")
    told = run(i, clock, "2026-11-04T14:05:00Z")
    assert [r["slot"] for r in told["failed"]] == ["morning"]
    assert [r["slot"] for r in told["issued"]] == ["week"]
    assert (
        str(path) in told["failed"][0]["why"]
        and "is not an edition as it was kept" in (told["failed"][0]["why"])
    )
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock.at += timedelta(seconds=seconds)

    i.follow(until=instant("2026-11-04T14:20:00Z"), every=600, sleep=sleep)
    assert path.read_text() == "{" and len(slept) == 2
    assert not list((i.root / "2026-11-04").glob("*-morning.json"))
    # The week's edition broken after it was issued: the next issue is compared with the one
    # before it that can be read, and what was issued is refused by the file that is broken.
    week = i.store.find("basketball", "four", told["issued"][0]["edition"])
    week.write_text("{")
    (three,) = run(i, clock, "2026-11-04T20:01:00Z")["issued"]
    assert i.store.read("basketball", "four", three["edition"])["changes"]["edition"] is None
    with pytest.raises(ValueError, match=str(week)):
        i.issues()


def test_two_slots_due_at_once_issue_the_one_edition(place, tmp_path):
    slots = (Slot("first", days=0, clock="09:00"), Slot("second", days=0, clock="09:00"))
    i, clock = issuer(place, tmp_path, slots=slots)
    run(i, clock, START)
    told = run(i, clock, MORNING)
    one, two = [r for r in told["issued"] if r["for"] == "2026-11-04"]
    assert one["edition"] == two["edition"] and one["kept"] == two["kept"]
    assert len(i.issues()) == len(told["issued"])


def test_a_replay_of_the_last_hour_is_a_replay_and_kept_apart(tmp_path, capsys, monkeypatch):
    """Replayed 40 minutes after its time, an edition is kept within the hour, so the folder
    of editions does not call it rebuilt. The issue is still a replay, apart from what is
    published, and says it is a reconstruction."""
    from statseye.engine.season import views
    from statseye.engine.season.__main__ import main

    now = instant("2026-11-04T14:40:00Z")

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(module, "datetime", Now)
    folder = tmp_path / "editions"
    assert main(["issue", "--sport", "basketball", "--editions", str(folder), "--draws",
                 str(DRAWS), "--at", START, "--until", "2026-11-04T14:10:00Z", "--every",
                 "130"]) == 0  # fmt: skip
    runs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert all(r["replay"] for r in runs)
    said = [(r["slot"], r["replay"], r["rebuilt"], r["kept"]) for r in runs[-1]["issued"]]
    assert said == [("morning", True, True, stamp(now)), ("week", True, True, stamp(now))]
    assert [r["rebuilt"] for r in Editions(folder / "replay").all("basketball", "four")] == [
        False, False]  # fmt: skip
    assert issues(folder, "basketball", "four") == [] and not Editions(folder).all(
        "basketball", "four")  # fmt: skip
    app = Application([league(tmp_path / "four.sqlite")], editions=folder)
    assert views.issued(app, app.select({"cutoff": stamp(now), "draws": DRAWS}))["issues"] == []
    assert main(["issue", "--sport", "basketball", "--editions", str(folder), "--draws",
                 str(DRAWS), "--at", "2026-11-04T14:41:00Z"]) == 2  # fmt: skip
    assert "still to come" in capsys.readouterr().err


def _stopped(monkeypatch, kind):
    """A run stopped just before it writes a record of a kind."""
    once = module._once

    def stop(path, record):
        if record.get("kind") == kind:
            raise KeyboardInterrupt
        once(path, record)

    monkeypatch.setattr(module, "_once", stop)
    return once


def test_an_edition_kept_by_other_code_than_its_try_is_not_issued(place, tmp_path, monkeypatch):
    """Kept already, the same in every part, by other code: it is not the try's, and the issue
    fails, then is missed. Changed after a stop to say other code kept it: the same."""
    from statseye.engine import version

    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    e = edition(i.app, cutoff=MORNING, draws=DRAWS, day="2026-11-04")
    running = version.running
    with monkeypatch.context() as m:
        m.setattr(version, "running", lambda: running() | {"code": "other"})
        i.store.keep(e, now=instant("2026-11-04T14:01:00Z"))
    told = run(i, clock, "2026-11-04T14:02:00Z")
    assert "was kept by other code than its try's" in told["failed"][0]["why"]
    assert run(i, clock, AFTER)["failed"][0]["slot"] == "morning"

    j, clock = issuer(place, tmp_path / "two")
    run(j, clock, START)
    with monkeypatch.context() as m:
        _stopped(m, "issued")
        with pytest.raises(KeyboardInterrupt):
            run(j, clock, "2026-11-04T14:03:00Z")
    (kept,) = j.store.all("basketball", "four", "2026-11-04")
    held = json.loads(Path(kept["path"]).read_text())
    Path(kept["path"]).write_text(json.dumps(held | {"code": held["code"] | {"code": "other"}}))
    assert "was kept by other code than its try's" in run(j, clock, AFTER)["failed"][0]["why"]


def test_a_record_of_an_edition_kept_late_is_refused_though_written(place, tmp_path, monkeypatch):
    """Whatever wrote it, a record that an edition kept after its grace was issued is not
    read."""
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    clock.at = END
    monkeypatch.setattr(module, "edition", _slow(clock, TINY))
    monkeypatch.setattr(Issuer, "_timely", lambda self, *found: True)
    (morning,) = i.run()["issued"]
    assert morning["slot"] == "morning" and instant(morning["kept"]) == END + TINY
    with pytest.raises(ValueError, match="not there between its time and its grace"):
        i.issues()


def test_a_try_kept_late_and_stopped_is_missed_the_next_time(place, tmp_path, monkeypatch):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    clock.at = END - timedelta(seconds=1)
    with monkeypatch.context() as m:
        m.setattr(module, "edition", _slow(clock, timedelta(seconds=2)))
        _stopped(m, "missed")
        with pytest.raises(KeyboardInterrupt):
            i.run()
    told = run(i, clock, AFTER)
    assert told["issued"] == [] and told["missed"][0]["late"]["kept"] == stamp(
        END + timedelta(seconds=1))  # fmt: skip


def test_the_try_that_kept_its_edition_is_found_after_one_that_did_not(
    place, tmp_path, monkeypatch
):
    i, clock = issuer(place, tmp_path)
    run(i, clock, START)
    with monkeypatch.context() as m:
        m.setattr(module, "edition", lambda *a, **k: 1 / 0)
        assert run(i, clock, "2026-11-04T14:01:00Z")["failed"]
    with monkeypatch.context() as m:
        _stopped(m, "issued")
        with pytest.raises(KeyboardInterrupt):
            run(i, clock, "2026-11-04T14:03:00Z")
    assert len(list(i.root.glob("tries/2026-11-04/*-morning/*.begun.json"))) == 2
    (r,) = run(i, clock, AFTER)["issued"]
    assert r["slot"] == "morning" and r["begun"] == r["kept"] == "2026-11-04T14:03:00.000000Z"


def test_each_is_compared_with_the_issue_before_it_of_its_own_day_first(place, tmp_path):
    """Between two issues of the 4th, one of the 11th: the later of the 4th is compared with
    the earlier of the 4th."""
    slots = (Slot("a", days=0, clock="09:00"), Slot("b", days=7, clock="10:00"),
             Slot("c", days=0, clock="11:00"))  # fmt: skip
    i, clock = issuer(place, tmp_path, slots=slots)
    run(i, clock, START)
    said = {}
    for at in ("2026-11-04T14:00:00Z", "2026-11-04T15:00:00Z", "2026-11-04T16:00:00Z"):
        for r in run(i, clock, at)["issued"]:
            said[(r["for"], r["slot"])] = r["edition"]
    c = i.store.read("basketball", "four", said[("2026-11-04", "c")])
    assert said[("2026-11-11", "b")] and c["changes"]["edition"] == said[("2026-11-04", "a")]


SAVED = Path(".data/models/season-2026.jsonl"), Path(".data/models/nba-2026.json")


@pytest.mark.skipif(
    os.environ.get("STATSEYE_FULL_ARCHIVE") != "1" or not SAVED[0].exists(),
    reason="set STATSEYE_FULL_ARCHIVE=1 with the local NBA archive and its frozen forecasts",
)
def test_one_issue_before_each_start_reaches_every_game_s_player_forecast(tmp_path):
    """On the saved 2025-26 schedule, with nothing simulated: how many games with frozen player
    forecasts have an issue from when the forecast is issued to their start. A count of times,
    not of anything forecast. Walked as the schedule stood at each change, a day is owed an
    issue only where its games were known when it was due: not the week before a playoff day
    scheduled later."""
    from statseye.engine.season.frozen import Frozen
    from statseye.engine.season.places import archived

    frozen = Frozen.read(SAVED[0], bundle=SAVED[1])
    place = archived(tmp_path / "nba.sqlite", 2026, data=Path(".data/nba"),
                     plays=[Path(".data/realtime/plays")])  # fmt: skip
    app = Application([place], patience=None, frozen={place.key: frozen})
    zone = ZoneInfo("America/New_York")
    rows = [r for r in frozen.rows.values() if r["players"]]

    def reached(slots, walked):
        i = Issuer(app, tmp_path / "e", slots=slots)
        every = i.due(place.end)
        found = i.owed(min(x.at for x in every), place.end) if walked else every
        days = {}
        for x in found:
            days.setdefault(x.day, []).append(x.at)
        return len(found), sum(any(
            instant(r["cutoff"]) <= t < instant(r["starts_at"])
            for t in days.get(instant(r["starts_at"]).astimezone(zone).date(), [])) for r in rows)  # fmt: skip

    assert (len(frozen.rows), len(rows)) == (1230, 1216)
    assert reached(SLOTS[:5], False) == (1060, 272)
    assert reached(SLOTS[:5], True) == (820, 272)
    assert reached(None, True) == (1447, 1216)
