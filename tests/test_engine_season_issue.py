"""Editions issued on a fixed schedule: each made as of its time, kept whole, and every issue
accounted for, issued or missed, with nothing made later passed off as issued then."""

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("numpy")

from statseye.core import instant, stamp
from statseye.engine.season import issue as module
from statseye.engine.season.application import Application
from statseye.engine.season.edition import Editions, edition
from statseye.engine.season.issue import GRACE, SLOTS, Issuer, Slot, issues
from statseye.engine.season.places import league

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
    due = [(d.isoformat(), s.name, stamp(at)) for d, s, at in i.due(instant(START))]
    of_4th = [x for x in due if x[0] == "2026-11-04"]
    # 9 AM and 6 PM in New York, and three hours and half an hour before its 23:00 UTC game.
    assert of_4th == [
        ("2026-11-04", "week", "2026-10-28T13:00:00.000000Z"),
        ("2026-11-04", "eve", "2026-11-03T23:00:00.000000Z"),
        ("2026-11-04", "morning", MORNING),
        ("2026-11-04", "three-hours", "2026-11-04T20:00:00.000000Z"),
        ("2026-11-04", "half-hour", "2026-11-04T22:30:00.000000Z"),
    ]
    assert [x[2] for x in due] == sorted(x[2] for x in due)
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
    other = Issuer(Application([place], editions=tmp_path), tmp_path, draws=200)
    with pytest.raises(ValueError, match="issues on another schedule, begun 2026-11-04T12"):
        other.run(instant(START) + timedelta(hours=3))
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
    due = {(d.isoformat(), s.name): stamp(at) for d, s, at in i.due(instant(START))}
    day = early.starts.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    assert due[(day, "three-hours")] == stamp(early.starts - timedelta(hours=3))
    assert due[(day, "half-hour")] == stamp(early.starts - timedelta(minutes=30))
    assert not [k for k in due if k[0] == "2026-11-04"]


def test_one_that_does_not_read_back_whole_is_not_said_to_be_issued(place, tmp_path, monkeypatch):
    from statseye.engine.season.edition import _id

    i, clock = issuer(place, tmp_path / "one")
    run(i, clock, START)
    read = Editions.read

    def changed(self, sport, competition, id):
        return read(self, sport, competition, id) | {"why": "changed on the way back"}

    monkeypatch.setattr(Editions, "read", changed)
    told = run(i, clock, "2026-11-04T14:01:00Z")
    assert "does not read back as the edition made" in told["failed"][0]["why"]
    monkeypatch.setattr(Editions, "read", read)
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
    says so."""
    i = Issuer(Application([place], editions=tmp_path), tmp_path, draws=DRAWS)
    i.run(START)
    (r, _) = i.run("2026-11-04T14:05:00Z")["issued"]
    assert r["rebuilt"] and instant(r["kept"]) > datetime(2026, 12, 1, tzinfo=UTC)
    assert r["noticed"] == "2026-11-04T14:05:00.000000Z"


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
    # The half-hour issue was missed by then, though it was found missed only on the 6th.
    assert [(r["slot"], r["kind"]) for r in told["issues"]] == [
        ("morning", "issued"), ("week", "issued"), ("three-hours", "issued"),
        ("half-hour", "missed")]  # fmt: skip
    # Missed only once its grace is over.
    half = [
        r["slot"] for r in issues(tmp_path, "basketball", "four", instant("2026-11-04T22:59:59Z"))
    ]
    assert "half-hour" not in half
    assert "half-hour" in [r["slot"] for r in issues(tmp_path, "basketball", "four",
                                                     instant("2026-11-04T23:00:00Z"))]  # fmt: skip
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
    assert "Issued, kept 2026-11-04T14:05:00.000000Z" in shown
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
    assert "give one of --nba, --night and --sport" in capsys.readouterr().err
    assert main(["issue", "--sport", "basketball", "--editions", str(folder), "--until",
                 START]) == 2  # fmt: skip
    assert "--until goes with --at" in capsys.readouterr().err


def test_grace_is_less_than_what_makes_an_edition_rebuilt():
    from statseye.engine.season.edition import LATE

    assert GRACE < LATE
