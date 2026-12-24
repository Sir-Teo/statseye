"""What a watch does when things go wrong around it: stopped halfway, the service locked or gone,
its editions lost, others' files beside its own, and player forecasts that come due with nothing
else new."""

import json
import shutil
import sqlite3
import time
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_current import (
    DRAWS,
    FIRST,
    HOUR,
    LISTS,
    MIN,
    SIX,
    STEP,
    Clock,
    _opener,
    _service,
    _stopped_copying,
    _watch,
    write,
)
from test_engine_season_frozen import made

from statseye import Ledger
from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import current, recorded
from statseye.engine.season.current import NOTHING, Watch
from statseye.engine.season.frozen import Frozen, reread

NOON = FIRST
LEAD = 30 * MIN


@pytest.fixture
def noon(tmp_path):
    """The service at noon, with the night's two games listed, and a clock that says so."""
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS[:1])
    service = _service(tmp_path)
    service.supply.poll(NOON)
    clock = Clock()
    clock.at = NOON
    yield service, clock
    service.close()


def _answers(watch, *as_of):
    return watch.status(*as_of)["answers"]


# One time of reading.


def test_a_stopped_watch_ages_by_the_clock_whoever_reads_it(noon, tmp_path, capsys):
    from statseye.engine.season.__main__ import main

    _, clock = noon
    w = _watch(tmp_path, clock, replay=False)
    w.tick()
    assert _answers(w)["season"]["status"] == "current"
    clock.at += 2 * HOUR
    s = w.status()
    assert s["as_of"] == stamp(NOON + 2 * HOUR) and s == w.status(clock.at)
    assert s["answers"]["season"]["stale"] == ["too old", "not checked since"]
    assert w.coverage()["as_of"] == s["as_of"]
    # Read by the command, with no clock of its own, it is as of now: long after.
    base = [str(tmp_path / "live"), str(tmp_path / "follower"), "--into", str(tmp_path / "watch")]
    assert main(["current", "status", *base]) == 0
    now = json.loads(capsys.readouterr().out)
    assert now["as_of"] > s["as_of"] and now["answers"]["season"]["status"] == "stale"
    assert "the day turned" in now["answers"]["season"]["stale"]
    for action, told in (("status", w.status), ("coverage", w.coverage)):
        assert main(["current", action, *base, "--as-of", stamp(NOON)]) == 0
        assert json.loads(capsys.readouterr().out) == told(NOON)


def test_a_replay_is_read_as_of_its_own_end_by_whoever_has_no_clock(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    other = Watch(w.service, w.follower, w.folder, opener=_opener)
    assert other.status() == w.status() and other.status()["as_of"] == stamp(NOON)
    assert other.coverage() == w.coverage()
    # By the replay's own clock, moved on, it ages as any other does.
    clock.at += 2 * HOUR
    assert _answers(w)["season"]["status"] == "stale"
    assert other.status()["as_of"] == stamp(NOON)


def test_a_tick_stopped_before_it_was_written_down_leaves_its_prediction_and_says_so(
        noon, tmp_path, monkeypatch):  # fmt: skip
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    before = w.status()
    clock.at += HOUR

    def crash(told):
        raise KeyboardInterrupt

    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", crash)
        w.tick()
    # Nothing says that it was published, so noon's is the last that was.
    s = w.status()
    a = s["answers"]["season"]
    assert (s["as_of"], a["made"], a["status"]) == (stamp(NOON + HOUR), stamp(NOON), "stale")
    assert (s["delivery"]["predictions"], s["delivery"]["unfinished"]) == (1, 0)
    (left,) = w.unconfirmed()
    assert (left["at"], left["available"]) == (stamp(NOON + HOUR), None)
    # Started again, it finds nothing new but that: it is published from then, and no earlier.
    clock.at += MIN
    again = _watch(tmp_path, clock)
    c = again.tick()
    assert (c["why"], c["made"], list(c["records"])) == (NOTHING, None, [left["name"]])
    a = _answers(again)["season"]
    assert (a["made"], a["available"], a["uncertain"], a["checked"], a["finished"]) == (
        stamp(NOON + HOUR), stamp(NOON + HOUR + MIN), stamp(NOON + HOUR),
        stamp(NOON + HOUR + MIN), False)  # fmt: skip
    assert a["status"] == "current" and again.unconfirmed() == []
    # It read the service as it was made, which is when the watch is known to have run again.
    d = again.status()["delivery"]
    assert (d["checks"], d["predictions"], d["unfinished"]) == (2, 2, 1)
    assert d["gaps"] == [{"from": stamp(NOON), "to": stamp(NOON + HOUR), "seconds": 3600.0,
                          "current_again": stamp(NOON + HOUR + MIN), "recovery": 60.0}]  # fmt: skip
    assert again.status(NOON + HOUR) == s and again.status(NOON) == before
    assert before["answers"]["season"]["finished"]


# The service cannot be read.


def _locked(real, times):
    """Refuse as SQLite does where another program holds the ledger, so many times."""
    left = [times]

    def busy(*a, **kw):
        if left[0] > 0:
            left[0] -= 1
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **kw)

    return busy


@pytest.mark.parametrize(("name", "stage"), [("stands", "read"), ("snapshot", "copy")])
def test_a_service_locked_for_a_moment_is_read_again_within_the_tick(
        noon, tmp_path, monkeypatch, name, stage):  # fmt: skip
    _, clock = noon
    w = _watch(tmp_path, clock)
    monkeypatch.setattr(recorded, name, _locked(getattr(recorded, name), current.TRIES - 1))
    c = w.tick()
    assert c["made"] and c["retried"] == [
        {"stage": stage, "why": "OperationalError: database is locked"}] * 2  # fmt: skip
    assert w.status()["delivery"]["retried"] == 2 and w.status()["delivery"]["failed"] == 0
    assert len(list((w.folder / "pins").iterdir())) == 1


@pytest.mark.parametrize(("name", "stage", "said"), [
    ("stands", "read", "the service could not be read, 3 times: OperationalError: database is locked"),
    ("snapshot", "copy", "the service could not be copied, 3 times: OperationalError: database is locked"),
])  # fmt: skip
def test_a_first_tick_that_cannot_read_says_where_it_failed_and_the_next_goes_on(
        noon, tmp_path, monkeypatch, name, stage, said):  # fmt: skip
    _, clock = noon
    w = _watch(tmp_path, clock)
    monkeypatch.setattr(recorded, name, _locked(getattr(recorded, name), current.TRIES))
    heard = []

    def sleep(seconds):
        if len(w.checks()) == 1:
            heard.append(w.status())
        clock.at += timedelta(seconds=seconds)

    w.follow(until=clock.at + 90 * timedelta(seconds=1), every=60, sleep=sleep, say=heard.append)
    first, told, second = heard
    assert (first["made"], first["why"], first["stage"]) == (None, said, stage)
    assert told["answers"]["season"] == {"status": "unavailable", "why": said}
    assert second["made"] and second["at"] == stamp(NOON + MIN)
    # It stopped at its time, and not a whole wait after it.
    assert clock.at == NOON + 90 * timedelta(seconds=1)
    assert len(list((w.folder / "pins").iterdir())) == 1


def test_through_a_long_outage_the_last_prediction_is_stale_and_then_current_again(
        noon, tmp_path):  # fmt: skip
    """The follower's folder is gone for six minutes, as a disk taken out would leave it."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    away = tmp_path / "away"
    (tmp_path / "follower").rename(away)
    for n in range(1, 4):
        clock.at = NOON + 2 * n * MIN
        c = w.tick()
        assert (c["made"], c["watermarks"], c["stage"]) == (None, None, "read")
        assert "follow.sqlite is not there" in c["why"]
    a = _answers(w)["season"]
    assert (a["status"], a["stale"]) == ("stale", ["the service could not be read since"])
    assert a["checked"] == stamp(NOON) and a["unread"] == {"at": stamp(NOON + 6 * MIN),
                                                          "why": c["why"]}  # fmt: skip
    assert w.status()["delivery"]["outages"] == [{
        "from": stamp(NOON + 2 * MIN), "to": None, "seconds": None, "current_again": None,
        "recovery": None, "checks": 3, "why": c["why"]}]  # fmt: skip
    away.rename(tmp_path / "follower")
    clock.at = NOON + 8 * MIN
    assert w.tick()["why"] == NOTHING
    s = w.status()
    assert (s["answers"]["season"]["status"], s["answers"]["season"]["unread"]) == ("current", None)
    d = s["delivery"]
    assert (d["failed"], d["predictions"], d["gaps"]) == (3, 1, [])
    assert d["outages"] == [{
        "from": stamp(NOON + 2 * MIN), "to": stamp(NOON + 8 * MIN), "seconds": 360.0,
        "current_again": stamp(NOON + 8 * MIN), "recovery": 0.0, "checks": 3,
        "why": c["why"]}]  # fmt: skip


def test_a_folder_that_was_never_a_service_s_is_written_down_and_stops_the_watch(
        noon, tmp_path, capsys):  # fmt: skip
    from statseye.engine.season.__main__ import main

    _, clock = noon
    w = Watch(tmp_path / "nowhere", tmp_path / "follower", tmp_path / "w", opener=_opener,
              clock=clock)  # fmt: skip
    with pytest.raises(Unsupported, match="season.sqlite is not there"):
        w.follow(sleep=lambda s: pytest.fail("it went on"))
    assert [(c["stage"], "is not there" in c["why"]) for c in w.checks()] == [("read", True)]
    # With ledgers that can be read, but no service's: found out as they are copied.
    mark = tmp_path / "live" / "archive.json"
    was = mark.read_text()
    mark.unlink()
    w = _watch(tmp_path, clock)
    with pytest.raises(Unsupported, match="it is no service's folder"):
        w.tick()
    assert [c["stage"] for c in w.checks()] == ["copy"] and w._claims() == []
    # Once there has been a prediction, the same is an outage: said, and tried again.
    mark.write_text(was)
    assert w.tick()["made"]
    mark.unlink()
    clock.at += HOUR
    c = w.tick()
    assert c["made"] is None and "it is no service's folder" in c["why"]
    assert _answers(w)["season"]["stale"] == ["too old"]
    mark.write_text(was)
    assert w.tick()["made"]
    # From the command, the same: refused in one line.
    told = main(["current", "follow", str(tmp_path / "nowhere"), str(tmp_path / "follower"),
                 "--into", str(tmp_path / "w2")])  # fmt: skip
    assert told == 2 and "season.sqlite is not there" in capsys.readouterr().err


def test_a_ledger_between_two_states_is_waited_for_even_before_the_first_prediction(
        noon, tmp_path):  # fmt: skip
    """Its log there and its index not, as while the service is being started."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    index = tmp_path / "live" / "season.sqlite-shm"
    index.rename(tmp_path / "aside")
    c = w.tick()
    assert (c["made"], c["stage"], len(c["retried"])) == (None, "read", current.TRIES - 1)
    assert "Unsettled" in c["why"] and "has a log without its index" in c["why"]
    (tmp_path / "aside").rename(index)
    clock.at += MIN
    assert w.tick()["made"]


def test_a_copy_of_a_ledger_held_by_another_program_is_refused_in_time(tmp_path, monkeypatch):
    """Held for good by a program that lets no other read it: refused, where SQLite's own
    copying waits for as long as it is held."""
    monkeypatch.setattr(recorded, "BUSY", 0.3)
    a = sqlite3.connect(tmp_path / "a.sqlite", isolation_level=None)
    a.execute("PRAGMA journal_mode=WAL")
    a.execute("CREATE TABLE t(x)")
    for end in ("", "-wal", "-shm"):  # As a program that died left it, its log and index there.
        shutil.copy(tmp_path / f"a.sqlite{end}", tmp_path / f"b.sqlite{end}")
    a.close()
    held = sqlite3.connect(tmp_path / "b.sqlite", isolation_level=None)
    held.execute("PRAGMA locking_mode=EXCLUSIVE")
    held.execute("INSERT INTO t VALUES (1)")
    assert recorded._beside(tmp_path / "b.sqlite") == (True, True)
    with pytest.raises(sqlite3.OperationalError, match="b.sqlite is held by another program"):
        begun = time.monotonic()
        recorded._copy(tmp_path / "b.sqlite", tmp_path / "c.sqlite")
    assert 0.3 < time.monotonic() - begun < 2.0
    held.close()


# What is the watch's own.


def test_a_watch_begins_in_an_empty_folder_outside_those_it_reads(noon, tmp_path):
    _, clock = noon
    with pytest.raises(ValueError, match="holds the service's folder"):
        Watch(tmp_path / "live", tmp_path / "follower", tmp_path, opener=_opener, clock=clock)
    mine = tmp_path / "watch" / "pins" / "000" / "note"
    mine.parent.mkdir(parents=True)
    mine.write_text("mine")
    w = _watch(tmp_path, clock)
    with pytest.raises(ValueError, match="is no watch's and not empty: it holds pins"):
        w.tick()
    assert mine.read_text() == "mine" and not (w.folder / "watch.json").exists()


def test_only_the_files_of_a_pin_the_watch_claimed_are_ever_taken_away(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock, keep=1)
    first = w.tick()["made"]
    pins = w.folder / "pins"
    pin = pins / f"{first}-0"
    # Somebody's own: a folder, a whole snapshot, a file put inside one of the watch's pins, and
    # a folder of the name its next pin would take.
    (pins / "000").mkdir()
    (pins / "000" / "note").write_text("mine")
    recorded.snapshot(w.service, w.follower, pins / "111", clock=clock)
    (pin / "service" / "note").write_text("mine")
    clock.at += HOUR
    taken = pins / f"{current._compact(clock.at)}-0"
    taken.mkdir()
    (taken / "note").write_text("mine")
    assert w.tick()["made"]
    assert w.made()[-1]["inputs"]["pin"] == f"{taken.name[:-1]}1"
    for folder in (pins / "000", taken, pin / "service"):
        assert [p.name for p in folder.iterdir()] == ["note"]
    assert (pins / "111" / "pinned.json").exists()
    assert (pins / "111" / "service" / "season.sqlite").exists()
    # Of its own pin only the file put there is left, and the folder it is in.
    assert sorted(p.name for p in pin.rglob("*")) == ["note", "service"]
    assert len(w._claims()) == 1


def test_nothing_is_taken_away_through_a_link_to_elsewhere(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock, keep=1)
    pin = w.folder / "pins" / f"{w.tick()['made']}-0"
    kept = tmp_path / "kept"
    (pin / "service").rename(kept)
    (pin / "service").symlink_to(kept)

    def files():  # But SQLite's own beside a ledger, which go as its last reader does.
        return sorted(p.name for p in kept.iterdir() if not p.name.endswith(("-shm", "-wal")))

    before = files()
    clock.at += HOUR
    assert w.tick()["made"]
    assert files() == before and "season.sqlite" in before


def test_what_a_stopped_copy_left_is_taken_away_by_the_next_tick(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    _stopped_copying(w)
    left = w.folder / "pins" / w._claims()[0]
    assert (left / "service" / "season.sqlite").exists() and w.checks() == w.made() == []
    clock.at += MIN
    made = w.tick()["made"]
    assert [p.name for p in (w.folder / "pins").iterdir()] == [f"{made}-0"] == w._claims()


def test_one_watch_at_a_time_runs_in_a_folder(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    other = _watch(tmp_path, clock)

    def sleep(seconds):
        with pytest.raises(ValueError, match="another watch runs in"):
            other.tick()
        assert _answers(other)["season"]["status"] == "current"  # Reading stops for nothing.
        clock.at += timedelta(seconds=seconds)

    w.follow(until=NOON + MIN, sleep=sleep)
    assert other.tick()["why"] == NOTHING


# What is served.


def _edition(watch, name="tonight"):
    e = watch.made()[-1]["answers"][name]["edition"]
    return next((watch.folder / "editions").rglob(f"*-{e}.json"))


def _gone(path):
    path.unlink()


def _cut(path):
    path.write_bytes(path.read_bytes()[:-40])


def _changed(path):
    record = json.loads(path.read_text())
    record["edition"]["games"][0]["home"] = "another"
    path.write_text(json.dumps(record))


@pytest.mark.parametrize(("spoil", "why"), [
    (_gone, "is kept"), (_cut, "is not an edition as it was kept"),
    (_changed, "is not an edition as it was kept")])  # fmt: skip
def test_an_answer_whose_edition_does_not_read_back_is_not_served(noon, tmp_path, spoil, why):
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    first = w.made()[0]
    clock.at += HOUR
    w.tick()
    spoil(_edition(w))
    a = _answers(w)
    for name in ("tonight", "season"):
        assert a[name]["status"] == "unavailable"
        assert "does not read back" in a[name]["why"] and why in a[name]["why"]
        # The last one that does, dated as what it is.
        assert a[name]["last_good"]["status"] == "stale"
        assert a[name]["last_good"]["made"] == first["at"]
        assert a[name]["last_good"]["edition"] == first["answers"][name]["edition"]
    assert a["tonight"]["games"] is None
    assert a["tomorrow"]["status"] == "current" and "last_good" not in a["tomorrow"]
    # The next tick finds it out, and predicts again with nothing new from the service.
    clock.at += MIN
    c = w.tick()
    assert c["made"] and len(c["because"]) == 1 and "does not read back" in c["because"][0]
    assert w.made()[-1]["because"] == c["because"]
    assert {x["status"] for n, x in _answers(w).items() if n != "players"} == {"current"}


def test_an_answer_that_names_another_prediction_s_edition_is_not_served(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    clock.at += HOUR
    w.tick()
    first, last = (w.folder / "made" / f"{r['name']}.json" for r in w.made())
    for part, other in (("edition", "edition"), ("simulation", "edition"), ("day", "simulation")):
        record = json.loads(last.read_text())
        record["answers"]["tonight"][part] = (
            json.loads(first.read_text())["answers"]["tonight"][part]
            if part == other else "another")  # fmt: skip
        assert w.served(record, "tonight").endswith("is not the one this prediction was made with")
    record = json.loads(last.read_text())
    next(iter(record["answers"]["tonight"]["games"].values()))["digest"] = "another"
    assert "is not the one this prediction was made with" in w.served(record, "season")
    assert w.served(json.loads(last.read_text()), "season") is None


# Player forecasts.


def _games(service):
    return {g.id: g for g in service.records.read(NOON).season.fixtures if g.id in ("9006", "9011")}


def test_players_no_one_projects_are_unavailable_however_fresh_the_watch(noon, tmp_path):
    _, clock = noon
    w = _watch(tmp_path, clock)
    w.tick()
    a = _answers(w)["players"]
    assert (a["status"], a["stale"]) == ("unavailable", [])
    assert "no frozen per-game player forecasts were given" in a["why"]
    assert {d["status"] for d in a["days"].values()} == {"unavailable"}
    assert a["days"]["tonight"]["why"].startswith("no player is projected: none is played in")
    assert (a["given"], a["last_good"]) == (None, None)
    assert "simulation" not in a


def test_how_far_a_day_s_players_are_covered_leaves_out_what_is_called_off():
    """A day with one game projected and one postponed is covered whole; one with a game whose
    sides are not known yet is not."""
    origin = dict.fromkeys(("model", "model_id", "trained_through", "lead_seconds", "mode",
                            "rebuilt", "source", "issued", "forecast_id"), "x")  # fmt: skip
    played = {"id": "a", "status": "projected", "why": None, "origin": origin}
    off = {"id": "b", "status": "uncovered", "why": "none was made", "origin": None}

    def told(**games):
        return current._players({"for": "2026-11-04", "id": "e", "games": [
            {"id": id, "status": status} for id, status in games.items()], "players": {
                "status": "conditional", "why": "frozen", "games": [played, off]}})  # fmt: skip

    whole = told(a="upcoming", b="postponed")
    assert (whole["status"], whole["why"], whole["accounted"]) == (
        "available", None, {"projected": 1, "uncovered": 1})  # fmt: skip
    part = told(a="upcoming", c="upcoming")
    assert (part["status"], part["why"]) == (
        "partial", "1 of its 2 games projected: who plays in it is not known yet")  # fmt: skip
    none = told(b="upcoming")
    assert (none["status"], none["why"]) == (
        "unavailable", "none of its 1 game projected: none was made")  # fmt: skip
    assert told(b="canceled")["why"] == "no game is set for 2026-11-04"


def test_player_forecasts_are_taken_in_as_each_comes_due_with_nothing_else_new(noon, tmp_path):
    """Corran's game is at 11 PM, and Alder Bay's at 11:30 PM. Each is projected half an hour
    before, and the watch, which predicts on the hour otherwise, is there for both."""
    service, clock = noon
    g = _games(service)
    frozen = Frozen([made(g["9006"], SIX), made(g["9011"], SIX + STEP)])
    w = _watch(tmp_path, clock, frozen=frozen, refresh=2 * HOUR)
    clock.at = SIX - LEAD - MIN
    assert w.tick()["because"] == ["nothing was predicted yet"]
    a = _answers(w)["players"]
    due = stamp(SIX - LEAD)
    tonight = a["days"]["tonight"]
    assert (a["status"], tonight["status"], tonight["due"]) == ("unavailable", "unavailable", due)
    assert a["why"] == (f"tonight, none of its 2 games projected, the next due at {due}; "
                        "tomorrow, no game is set for 2026-11-05")  # fmt: skip
    assert a["days"]["tomorrow"]["why"] == "no game is set for 2026-11-05"
    assert {id: (x["status"], x["due"]) for id, x in tonight["games"].items()} == {
        "9006": ("not yet", due), "9011": ("not yet", stamp(SIX))}  # fmt: skip

    clock.at = SIX - LEAD
    # Due now, and not yet taken in.
    assert _answers(w)["players"]["stale"] == ["a player forecast came due"]
    assert _answers(w)["season"]["status"] == "current"
    c = w.tick()
    assert c["made"] and c["because"] == ["a player forecast came due",
                                          "the player forecasts changed"]  # fmt: skip
    a = _answers(w)["players"]
    tonight = a["days"]["tonight"]
    assert (a["status"], a["why"], tonight["status"]) == ("current", None, "partial")
    assert tonight["why"] == f"1 of its 2 games projected, the next due at {stamp(SIX)}"
    x = tonight["games"]["9006"]
    assert (x["status"], x["issued"], x["forecast"]) == (
        "projected", due, frozen.rows["9006"]["forecast_id"])  # fmt: skip
    # From a model of its own, which it names: no season is drawn with it.
    assert tonight["model"]["model_id"] == "model-a" and tonight["model"]["rebuilt"]
    assert "simulation" not in a and "simulation" not in tonight
    assert a["given"]["issued"] == 1
    assert w.coverage()["total"]["players projected before the start"] == 1

    clock.at = SIX
    c = w.tick()  # The first game begins, and the second's players come due.
    assert "a player forecast came due" in c["because"]
    assert _answers(w)["players"]["days"]["tonight"]["status"] == "available"
    cover = w.coverage()
    assert cover["total"]["players projected before the start"] == 2
    assert {g["game"]: g["players_last"] for g in cover["games"]} == dict.fromkeys(
        ("9006", "9011"), {"status": "projected", "why": None})  # fmt: skip


def test_a_forecast_that_comes_due_and_is_not_there_is_asked_for_once(noon, tmp_path):
    """When one is due is known from the schedule and the lead time, whether or not there is
    one: here there is none of Corran's game, and the next tick looks no further."""
    service, clock = noon
    w = _watch(tmp_path, clock, refresh=2 * HOUR,
               frozen=Frozen([made(_games(service)["9011"], SIX + STEP)]))  # fmt: skip
    clock.at = SIX - LEAD - MIN
    w.tick()
    clock.at += MIN
    assert w.tick()["because"] == ["a player forecast came due"]
    tonight = _answers(w)["players"]["days"]["tonight"]
    assert tonight["games"]["9006"]["status"] == "uncovered"
    assert tonight["why"] == f"none of its 2 games projected, the next due at {stamp(SIX)}"
    clock.at += MIN
    assert w.tick()["why"] == NOTHING
    last = {g["game"]: g["players_last"] for g in w.coverage()["games"]}
    assert last["9006"]["status"] == "uncovered" and "made no forecast" in last["9006"]["why"]


def test_a_file_of_player_forecasts_is_read_again_as_it_grows(noon, tmp_path):
    service, clock = noon
    g = _games(service)
    file = tmp_path / "players.jsonl"

    def put(*rows, end=""):
        file.write_text("".join(json.dumps(r) + "\n" for r in rows) + end)

    early = made(g["9006"], SIX - 8 * HOUR)  # As one issued at 2:30 PM, for this test.
    put()
    read = reread(file)
    assert read() is read()
    w = _watch(tmp_path, clock, frozen=read, refresh=10 * HOUR)
    w.tick()
    put(early)
    clock.at += MIN
    # What there is of it now is the same: the forecast is issued later, and is not looked at.
    assert w.tick()["because"] == ["the player forecasts changed"]  # Its lead time is known now.
    clock.at += MIN
    assert w.tick()["why"] == NOTHING
    clock.at = SIX - 8 * HOUR - LEAD
    assert w.tick()["because"] == ["the player forecasts changed"]
    assert _answers(w)["players"]["status"] == "current"
    # Cut off as it is written: those read last stand, and are said to be.
    put(early, end='{"event_id": "90')
    clock.at += MIN
    c = w.tick()
    assert c["why"] == NOTHING and c["players_why"].startswith("JSONDecodeError")
    a = _answers(w)
    assert a["players"]["stale"] == ["the player forecasts could not be read again since"]
    assert a["season"]["status"] == "current"
    # Started again on others, it predicts again and says what it was given.
    put(early, made(g["9011"], SIX - 8 * HOUR))
    again = _watch(tmp_path, clock, frozen=reread(file), refresh=10 * HOUR)
    clock.at += MIN
    assert again.tick()["because"] == ["the player forecasts changed"]
    assert again.made()[-1]["inputs"]["players"]["issued"] == 2
    put(early, end='{"event_id": "90')
    with pytest.raises(json.JSONDecodeError):  # Wrong from the start, there are none to keep.
        _watch(tmp_path, clock, frozen=reread(file), refresh=10 * HOUR).tick()


def test_what_there_is_of_the_player_forecasts_tells_nothing_of_one_issued_later(noon):
    service, _ = noon
    g = _games(service)
    one = Frozen([made(g["9006"], SIX)], lead=1800)
    two = Frozen([made(g["9006"], SIX), made(g["9011"], SIX + STEP)], lead=1800)
    before = SIX - LEAD
    assert one.known(before) == two.known(before)
    assert one.known(SIX) != two.known(SIX)
    assert (two.known(before)["issued"], two.known(SIX)["issued"]) == (1, 2)


# The command.


def test_the_command_follows_until_a_time_and_says_each_prediction(noon, tmp_path, monkeypatch, capsys):  # fmt: skip
    from statseye.engine.season.__main__ import main

    monkeypatch.setattr(recorded, "nba", lambda into, data, forecast="doubted": _opener(into))
    base = [str(tmp_path / "live"), str(tmp_path / "follower"), "--into", str(tmp_path / "w"),
            "--draws", str(DRAWS)]  # fmt: skip
    assert main(["current", "tick", *base, "--until", "2026-11-04T12:00:00Z"]) == 2
    assert "--until goes with follow" in capsys.readouterr().err
    until = stamp(instant(stamp(current.datetime.now(current.UTC))) + timedelta(seconds=2))
    assert main(["current", "follow", *base, "--every", "0.01", "--until", until]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert len(lines) == 1 and lines[0]["made"]
    assert main(["current", "status", *base]) == 0
    s = json.loads(capsys.readouterr().out)
    assert s["replay"] is False and s["delivery"]["predictions"] == 1
    assert s["delivery"]["checks"] >= 2

    def stop(self, **kw):
        raise KeyboardInterrupt

    monkeypatch.setattr(Watch, "follow", stop)
    assert main(["current", "follow", *base]) == 0
