"""A night run through the service with trouble: nothing may be lost, late or said otherwise."""

import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from itertools import permutations

import pytest

from statseye import Ledger
from statseye.core import canonical, stamp
from statseye.engine import chain
from statseye.engine.future import Unsupported
from statseye.engine.season import drill as module
from statseye.engine.season import synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.drill import (
    TROUBLES,
    Drill,
    Trouble,
    Turned,
    answer,
    answers,
    asking,
    damage,
    no_room,
    small,
    stretch,
)
from statseye.engine.season.operations import Spread, operations, page
from statseye.engine.season.service import (
    Damaged,
    Pace,
    Service,
    _status,
    incidents,
    look,
    measures,
)
from statseye.engine.season.timeline import Projector, Store

DUE = "it asked and projected whenever it was time"
MISSING = "nothing the source told is missing"


def drill(folder, night=None, **how):
    return Drill(folder, night or small(Ledger(":memory:")), draws=60, clock=Turned, **how)


@pytest.fixture(scope="module")
def night():
    return small(Ledger(":memory:"))


@pytest.fixture(scope="module")
def calm(tmp_path_factory, night):
    with drill(tmp_path_factory.mktemp("calm") / "s", night) as made:
        yield made.run()


@pytest.fixture(scope="module")
def rough(tmp_path_factory, night):
    with drill(tmp_path_factory.mktemp("rough") / "s", night, troubles=TROUBLES) as made:
        yield made.run()


def about(folder, *kinds):
    return [i["about"] for i in incidents(folder) if i["kind"] in (kinds or ("wrong",))]


def test_all_that_must_hold_does_with_every_trouble_there_is(calm, rough):
    assert {t.kind for t in TROUBLES} == set(module.KINDS)
    for made, lives in ((calm, 1), (rough, 5)):
        assert made.lives == lives
        assert {k: v for k, v in made.checks().items() if v} == {}
    assert about(calm.folder, "recovered") == []
    assert about(rough.folder, "recovered") == ["service"] * 4
    failed = [a for a in about(rough.folder) if a in ("supply", "projection", "disk")]
    assert failed == ["supply", "supply", "disk", "supply", "projection"]
    statuses = {line["status"] for line in module.polls(rough.folder / "kept")}
    assert {"taken", "doubted", "unreadable"} <= statuses


def test_a_possession_told_four_ways_ends_as_it_was_last_told(calm, night):
    (first, *_) = night.games
    rows = calm.site.shown[first]
    told = {}
    for a in rows:
        told.setdefault(a.key, []).append((a.points, a.actors))
    four = [v for v in told.values() if len(v) == 4]
    assert len(four) == 1
    assert [p for p, _ in four[0]] == [3, 2, 2, 2] and four[0][1] == four[0][3] != four[0][2]


def test_a_final_that_contradicts_the_play_list_is_flagged_for_as_long_as_it_stands(calm, night):
    id = night.games[1]
    told = [i for i in incidents(calm.folder) if i["about"] == f"differs:{id}"]
    assert [i["kind"] for i in told] == ["wrong", "over"]
    assert "its actions say" in told[0]["why"] and "another side won" in told[0]["why"]
    began, over = (module._time(i["at"]) for i in told)
    assert timedelta(minutes=29) < over - began < timedelta(minutes=31)


def test_the_same_drill_twice_is_the_same_to_the_last_projection(tmp_path, night):
    plan = [Trouble("behind", 5, 20, 0.2), Trouble("killed", 12, 1, where="writing")]
    ids = []
    for n in range(2):
        with drill(tmp_path / str(n), night, troubles=plan) as made:
            made.run(20)
        lines, _ = chain.read(tmp_path / str(n) / "projections" / "timeline.jsonl")
        ids.append([line["id"] for line in lines])
    assert ids[0] == ids[1] and len(ids[0]) > 50


def test_a_drill_goes_on_from_where_it_was_left(tmp_path, night, calm):
    folder = tmp_path / "s"
    for minutes in (10, 60, None):
        with drill(folder, night) as made:
            made.run(minutes)
            if minutes:
                with pytest.raises(ValueError, match="not over"):
                    made.checks()
    assert {k: v for k, v in made_checks(folder, night).items() if v} == {}


def made_checks(folder, night):
    with drill(folder, night) as made:
        made.run()
        return made.checks(again=5)


def test_several_nights_running(tmp_path):
    with drill(
        tmp_path / "s", small(Ledger(":memory:"), days=2), pace=Pace(turn=30, gap=60, every=3600)
    ) as made:
        made.run()
        assert len(made.night.games) == 4
        assert {k: v for k, v in made.checks(again=8).items() if v} == {}


@pytest.mark.parametrize("what", ["lost", "late", "other", "refused", "failed", "untold"])
def test_the_checks_notice(tmp_path, night, what, monkeypatch):
    """Each thing they look for, put there."""
    folder = tmp_path / "s"
    if what == "lost":
        # One play of the source never reaches the ledger.
        real = module._read
        monkeypatch.setattr(module, "_read", lambda a, e: real(a, e)[:-1])
    if what == "refused":
        monkeypatch.setattr(Projector, "_doubts", lambda *a: ((), "somebody forgot"))
    if what == "failed":
        real_add, times = Projector._add, []

        def add(self, *told):
            times.append(1)
            if len(times) == 5:
                raise RuntimeError("a mistake of ours")
            return real_add(self, *told)

        monkeypatch.setattr(Projector, "_add", add)
    with drill(folder, night, pace=Pace(turn=30, gap=60)) as made:
        made.run()
        if what == "late":
            lines = [json.loads(x) for x in (folder / "measures.jsonl").read_text().splitlines()]
            lines[40]["waits"] = [[lines[40]["bound"] + 1, 1]]
            (folder / "measures.jsonl").write_text("\n".join(map(canonical, lines)) + "\n")
        if what == "other":
            (folder / "answers.jsonl").write_text(
                canonical([["said", "corran", stamp(night.end)], "0" * 64, 0.1, 3]) + "\n"
            )
        if what == "untold":
            chain.Chain(folder / "incidents.jsonl").add(
                {"at": stamp(night.end), "kind": "wrong", "about": "supply", "why": "x"}
            )
        found = {k for k, v in made.checks(again=5).items() if v}
    right = {
        "lost": "nothing the source told is missing",
        "late": "no news waited longer than was promised",
        "other": "what was asked meanwhile has the same answer now",
        "refused": DUE,
        "failed": "nothing failed but in trouble",
        "untold": "everything that went wrong was put on record, once, and is over",
    }[what]
    assert right in found


# Another program asks meanwhile.


def test_nothing_is_due_that_was_not_done_and_what_was_excused_was_planned(calm, rough):
    for made, excused in ((calm, set()), (rough, {"down", "killed", "no room"})):
        told = made.coverage()
        assert not told.missed and not told.refused
        kinds = Counter(w.kind for w in told.windows)
        assert kinds["start"] == 1 and min(kinds["news"], kinds["quiet"], kinds["asking"]) > 300
        why = {w.excused for w in told.windows} - {""}
        assert {t.kind for t in made.troubles if str(t) in why} == excused
        assert why <= {str(t) for t in made.troubles}
        # Those are few, and the other windows are as short as the pace has them.
        assert sum(bool(w.excused) for w in told.windows) < 25
        usual = [(w.by - w.since).total_seconds() for w in told.windows
                 if w.kind == "news" and not w.excused]  # fmt: skip
        assert sorted(usual)[len(usual) // 2] < made.pace.bound(poll=0.5) + 2
        assert str(told).count("\n") == 4


def gone(real, night, first, last):
    """What a service does, but not between two minutes of the night."""

    def done(self, *told):
        minute = (self.clock() - night.start).total_seconds() / 60
        return None if first <= minute < last else real(self, *told)

    return done


@pytest.mark.parametrize(
    "what, first, last, kinds",
    [
        ("_due", -10, 10_000, {"start"}),
        ("_due", -10, 160, {"start", "news"}),
        ("_due", 60, 70, {"news", "quiet"}),
        ("_due", 60, 61, {"news"}),
        ("_due", 155, 10_000, {"news", "quiet"}),
        ("_take", 60, 70, {"asking"}),
        ("_take", 60, 61, {"asking"}),
        ("_take", 155, 175, {"asking"}),
    ],
)
def test_a_service_that_leaves_something_out_is_noticed(
    tmp_path, night, monkeypatch, what, first, last, kinds
):
    """Nothing else is wrong: it takes in, says and measures all else as ever."""
    monkeypatch.setattr(Service, what, gone(getattr(Service, what), night, first, last))
    with drill(tmp_path / "s", night, pace=Pace(turn=20, gap=20, wait=5, most=60)) as made:
        made.run()
        told = made.coverage()
        assert kinds <= {w.kind for w in told.missed}
        if last < 100:
            for w in told.missed:
                minutes = [(x - night.start).total_seconds() / 60 for x in (w.since, w.at)]
                assert minutes[0] >= first - 6 and minutes[1] <= last + 6
        found = {k: v for k, v in made.checks(again=2).items() if v}
        assert "was due by" in found[DUE]
        if what == "_due" and first < 0 and last < 10_000:
            assert set(found) == {DUE}  # None of the others can tell.


def test_one_refusal_among_many_projections_is_noticed(tmp_path, night, monkeypatch):
    """The next comes in time, so nothing is late for it."""
    real, times = Projector._doubts, []

    def once(self, *told):
        times.append(1)
        return ((), "somebody forgot") if len(times) == 40 else real(self, *told)

    monkeypatch.setattr(Projector, "_doubts", once)
    with drill(tmp_path / "s", night) as made:
        made.run()
        told = made.coverage()
        assert len(told.refused) == 1 and not told.missed
        assert made.checks(again=2)[DUE].startswith("1 projections could not be made")


def test_a_source_that_is_down_excuses_no_missing_projection(tmp_path, night, monkeypatch):
    """Nobody can ask it then, and the season is projected all the same."""
    down = (module.Trouble("down", 50, 30),)
    with drill(tmp_path / "well", night, troubles=down) as made:
        made.run()
        told = made.coverage()
        assert not told.missed and {w.kind for w in told.windows if w.excused} == {"asking"}
    monkeypatch.setattr(Service, "_due", gone(Service._due, night, 58, 72))
    with drill(tmp_path / "ill", night, troubles=down) as made:
        made.run()
        assert {w.kind for w in made.coverage().missed} == {"quiet"}


def test_what_the_service_says_of_its_own_timing_is_no_excuse(tmp_path, night, monkeypatch):
    """It calls itself hindered, and says it was killed when nobody planned to."""
    monkeypatch.setattr(Service, "_due", gone(Service._due, night, 60, 70))
    with drill(tmp_path / "s", night) as made:
        made.run()
        path = made.folder / "measures.jsonl"
        lines = [{**json.loads(x), "hindered": True} for x in path.read_text().splitlines()]
        path.write_text("".join(canonical(x) + "\n" for x in lines))
        chain.Chain(made.folder / "incidents.jsonl").add(
            {"at": stamp(night.start + timedelta(minutes=65)), "kind": "recovered",
             "about": "service", "why": "x"})  # fmt: skip
        assert made.coverage().missed and made.checks(again=2)[DUE]
        # A measurement that was lost says nothing either way.
        path.write_text("")
        assert all(w.kind in ("news", "quiet") for w in made.coverage().missed)


def test_a_drill_opened_after_its_end_is_still_held_against_its_source(
    tmp_path, night, monkeypatch
):
    real = module._read
    with monkeypatch.context() as patch:
        patch.setattr(module, "_read", lambda a, e: real(a, e)[:-1])
        with drill(tmp_path / "s", night) as made:
            made.run()
    with drill(tmp_path / "s", night) as again:
        again.run()
        assert again.lives == 0
        assert "not as the source has it" in again.checks(again=2)[MISSING]


def test_questions_asked_while_it_runs_have_the_answers_they_have_afterwards(tmp_path):
    """Opened to be read, the store is left as it is, whatever is half written."""
    with drill(tmp_path / "s", troubles=TROUBLES[:5]) as made:
        with asking(made, (small, {}), every=100):
            made.run()
            stop = time.monotonic() + 60
            while len(answers(made.folder)) < 2000 and time.monotonic() < stop:
                time.sleep(0.1)
        asked = answers(made.folder)
        assert len(asked) >= 2000 and {a[0][0] for a in asked} == {
            "said",
            "marks",
            "moved",
            "typed",
        }
        assert len({a[3] for a in asked}) > 1, "some were asked before the last projection"
        assert {k: v for k, v in made.checks(again=5).items() if v} == {}


def test_a_store_opened_to_be_read_changes_nothing(calm):
    folder = calm.folder / "projections"
    log = folder / "timeline.jsonl"
    whole = log.read_bytes()
    with log.open("ab") as file:
        file.write(b'{"half')
    try:
        store = Store(folder, reads=True)
        lines = store.lines()
        assert len(lines) == whole.count(b"\n") and log.read_bytes() == whole + b'{"half'
        for write in (lambda: store.add({}), lambda: store.keep(None)):
            with pytest.raises(Unsupported, match="read only"):
                write()
        with pytest.raises(Unsupported, match="read only"):
            Store(calm.folder / "nothing", reads=True).about({})
        assert not (calm.folder / "nothing").exists()
        assert store.load("0" * 64) is None
    finally:
        log.write_bytes(whole)


def test_an_answer_about_the_past_does_not_change_with_what_came_later(rough, night):
    records = rough.records(*rough._ledgers)
    store = Store(rough.folder / "projections", reads=True)
    late = Projector(records, night.provider, draws=60, seed=42, store=store)
    n = len(late.projections) // 2
    early = Projector(records, night.provider, draws=60, seed=42)
    early.projections = late.projections[:n]
    at = late.projections[n - 1].at
    early._found = [f for f in late._found if f[0] <= at]
    for kind in ("said", "marks", "moved", "typed"):
        for team in night.records.competition.ids:
            asked = [kind, team, stamp(late.projections[n - 1].at)]
            assert answer(early, asked) == answer(late, asked), asked


def test_time_goes_on_from_the_last_thing_written_whatever_it_was(tmp_path, night, monkeypatch):
    """Killed with a projection on disk and nothing yet said of it, or with news just taken in."""
    folder, meant = tmp_path / "s", []

    class Dead(BaseException):
        pass

    def stop(self, now, made):
        if made.at == now:  # And not the one it found when it was opened.
            meant.append(now)
            raise Dead

    with drill(folder, night) as made:
        made.run(30)
        made.clock.sleep(400)  # It is time for another, and the last sign of life is old.
        with monkeypatch.context() as patch:
            patch.setattr(Service, "_flags", stop)
            with pytest.raises(Dead), made._open() as service:
                made.clock.sleep(1)  # After the sign of life it gives on opening.
                service._project(made.clock())
    saved = Store(folder / "projections", reads=True).lines()[-1]["record"]["at"]
    assert saved == stamp(meant[0]) > measures(folder)[-1]["done"]
    with drill(folder, night) as again:
        assert again.clock() == meant[0]
        later = meant[0] + timedelta(seconds=90)
        fact = next(iter(Ledger(folder / "ledger.sqlite").view(
            night.records.sources[0].scope).changes(later)))  # fmt: skip
        with Ledger(folder / "ledger.sqlite") as ledger:
            ledger.append([module._with(fact, revision=99, received_at=stamp(later))],
                          provenance={})  # fmt: skip
    with drill(folder, night) as last:
        assert last.clock() == later


# Killed from outside, by the system.


def test_killed_for_good_and_started_again_by_hand(tmp_path):
    """The whole program, with a signal it cannot see, at no time of its choosing."""
    folder = tmp_path / "s"
    go = [sys.executable, "-m", "statseye.engine.season", "service", "drill", str(folder),
          "--games", "2", "--size", "four", "--draws", "60", "--trouble", "none"]  # fmt: skip
    for wait in (1.0, 0.4, 0.9):
        seen = len(measures(folder))
        running = subprocess.Popen(go, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 60
        while len(measures(folder)) < seen + 10 and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(wait)
        running.send_signal(signal.SIGKILL)
        assert running.wait() == -signal.SIGKILL
    ended = subprocess.run(go, capture_output=True, text=True, timeout=300)
    assert ended.returncode == 0, ended.stdout + ended.stderr
    assert about(folder, "recovered") == ["service"] * 3


# A full disk and damaged files.


def test_there_is_no_room_and_then_there_is(tmp_path):
    path = tmp_path / "log"
    log = chain.Chain(path)
    log.add({"n": 1})
    with no_room():
        for _ in range(2):
            with pytest.raises(OSError) as why:
                log.add({"n": 2})
            assert why.value.errno == errno.EFBIG
    log.add({"n": 3})
    assert [line["n"] for line in chain.read(path)[0]] == [1, 3] == [x["n"] for x in log.lines]


def test_what_a_failed_write_left_is_taken_away_before_the_next(tmp_path, monkeypatch):
    log = chain.Chain(tmp_path / "log")
    log.add({"n": 1})

    def full(_):
        raise OSError(errno.ENOSPC, "no space")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", full)
        with pytest.raises(OSError):
            log.add({"n": 2})
    assert b'"n":2' in log.path.read_bytes()
    log.add({"n": 3})
    assert [line["n"] for line in chain.read(log.path)[0]] == [1, 3]
    # What somebody else wrote is still not taken for our own.
    with log.path.open("ab") as file:
        file.write(b"x\n")
    with pytest.raises(RuntimeError, match="something else"):
        log.add({"n": 4})


def test_with_no_room_it_goes_on_says_so_and_asks_nobody(tmp_path, night):
    from test_engine_season_service import NOW, Supply, made

    from statseye.engine.season.service import Permit

    supply = Supply(asks=True)
    permit = Permit(supply.name, "a test", NOW, NOW + timedelta(days=1), 10, "to test")
    folder = tmp_path / "s"
    with made(folder, supply, permit) as service:
        service.turn()
        assert len(supply.polls) == 1
        for _ in range(5):
            service.sleep(30)
            with no_room():
                service.turn()
        # A request that cannot be counted is not made.
        assert len(supply.polls) == 1 and "disk" in service.alerts
        assert about(folder) == []
        # One it could not count does not hold up the next: the last was 155 seconds ago, not 5.
        service.sleep(5)
        service.turn()
        assert len(supply.polls) == 2
        service.sleep(60)
        service.turn()
        assert service.alerts == {}
    told = [(i["kind"], i["about"]) for i in incidents(folder)]
    assert told[1:-1].count(("wrong", "disk")) == told[1:-1].count(("over", "disk")) == 1
    assert told.index(("wrong", "disk")) < told.index(("over", "disk"))
    at = {(i["kind"], i["about"]): i["at"] for i in incidents(folder)}
    assert at["wrong", "disk"] == stamp(NOW + timedelta(seconds=30)), "when it began, not when said"


def test_a_damaged_sign_of_life_is_said_and_every_wait_is_then_the_longest(tmp_path):
    from test_engine_season_service import NOW, Supply, made

    from statseye.engine.season.service import Permit

    supply, folder = Supply(asks=True), tmp_path / "s"
    supply.bad = True
    permit = Permit(supply.name, "a test", NOW, NOW + timedelta(days=1), 30, "to test")
    with made(folder, supply, permit) as service:
        service.turn()
    for bad in (b"", b'{"format":', b"[1]", b"\xff\xfe"):
        (folder / "status.json").write_bytes(bad)
        with pytest.raises(Damaged):
            _status(folder)
        assert look(folder, NOW).state == "failing"
    start, polls = NOW + timedelta(seconds=5), len(supply.polls)
    with made(folder, supply, permit, start=start) as service:
        assert service.failed["supply"] == 1 and "no answer" in service.alerts["supply"]["why"]
        for _ in range(5):
            service.sleep(10)
            service.turn()
        assert len(supply.polls) == polls, "the longest wait is a minute here"
        service.sleep(10)
        service.turn()
        assert len(supply.polls) == polls + 1
    assert [i["kind"] for i in incidents(folder) if "cannot be read" in i["why"]] == ["started"]


def test_when_a_source_was_last_asked_is_not_known_either(tmp_path):
    from test_engine_season_service import NOW, Supply, made

    from statseye.engine.season.service import Permit

    supply, folder = Supply(asks=True), tmp_path / "s"
    permit = Permit(supply.name, "a test", NOW, NOW + timedelta(days=1), 30, "to test")
    with made(folder, supply, permit) as service:
        service.turn()
    (folder / "status.json").write_bytes(b"")
    start = NOW + timedelta(seconds=5)
    with made(folder, supply, permit, start=start) as service:
        for wait, polls in ((0, 1), (29, 1), (1, 2)):
            service.sleep(wait)
            service.turn()
            assert len(supply.polls) == polls


def test_an_incident_that_could_not_be_written_is_at_the_next_sign_of_life(tmp_path, monkeypatch):
    """Also when there was room for the sign of life itself, so that nothing seemed wrong."""
    from test_engine_season_service import Supply, made

    from statseye.engine.season.service import Record

    supply, folder = Supply(asks=False), tmp_path / "s"
    with made(folder, supply) as service:
        service.turn()
        supply.bad = True
        service.sleep(10)
        with monkeypatch.context() as patch:
            patch.setattr(Record, "say", lambda *a: (_ for _ in ()).throw(OSError("no space")))
            service.turn()
        assert about(folder) == [] and "supply" in service.alerts
        service.sleep(1)  # Before it asks again.
        service.turn()
        assert about(folder) == ["supply"]


def test_a_log_damaged_in_the_middle_is_refused_and_not_written_to(tmp_path, night):
    folder = tmp_path / "s"
    with drill(folder, night) as made:
        made.run(5)
    log = folder / "projections" / "timeline.jsonl"
    lines = log.read_bytes().split(b"\n")
    lines[2] = lines[2].replace(b"0", b"1", 1)
    log.write_bytes(b"\n".join(lines))
    held = log.read_bytes()
    # Seen from outside at once, before any service has come across it.
    (found, *_) = [w for w in look(folder, night.start).why if "is not what was written" in w]
    assert "timeline.jsonl" in found and "projection" not in about(folder)
    with drill(folder, night) as made:
        made.run(10)
    assert log.read_bytes() == held
    (why,) = {i["why"] for i in incidents(folder) if i["about"] == "projection"}
    assert "is not what was written" in why
    found = look(folder, made.clock())
    assert "is not what was written" in found.why[-1] and found.projections == 0
    with pytest.raises(ValueError, match="is not what was written"):
        Store(folder / "projections", reads=True).lines()


def test_damage_is_done_where_it_says(calm, tmp_path):
    assert not any(
        damage(tmp_path, what) for what in ("status", "seasons", "log", "polls", "measures")
    )
    with pytest.raises(KeyError):
        damage(tmp_path, "everything")


# The figures.


def test_a_percentile_is_a_value_that_was_measured():
    assert Spread.of([]) is None and Spread.of([(1.0, 0)]) is None
    one = Spread.of([(2.5, 1)])
    assert (one.n, one.p50, one.p95, one.p99, one.most) == (1, 2.5, 2.5, 2.5, 2.5)
    hundred = Spread.of([(float(v), 1) for v in range(100, 0, -1)])
    assert (hundred.p50, hundred.p95, hundred.p99, hundred.most) == (50, 95, 99, 100)
    # As often as it was measured, and not once.
    told = Spread.of([(1.0, 989), (9.0, 11)])
    assert (told.n, told.p50, told.p95, told.p99, told.most) == (1000, 1.0, 1.0, 9.0, 9.0)
    assert Spread.of([(1.0, 990), (9.0, 10)]).p99 == 1.0
    # Where the share falls between two of them it is the upper, so half are no more than it.
    few = Spread.of([(1.0, 1), (2.0, 1), (3.0, 1)])
    assert (few.p50, few.p95, few.p99) == (2.0, 3.0, 3.0)


def test_the_figures_are_those_of_the_records_themselves(calm, night):
    """Counted again from the ledgers: what was new at each projection, and how long it had waited."""
    records = calm.records(*calm._ledgers)
    held, lines = measures(calm.folder), chain.read(calm.folder / "projections/timeline.jsonl")[0]
    assert len(held) == len(lines)
    seen = {}
    for n, line in enumerate(lines):
        at, marks = module._time(line["record"]["at"]), line["record"]["watermarks"]
        news, revised = [], 0
        for source in records.sources:
            for ledger, mark in zip((source.ledger, source.plays), marks[0], strict=True):
                for f in ledger.view(source.scope, watermark=mark).changes(at):
                    key = id(ledger), f.key, f.revision
                    if key not in seen:
                        seen[key] = n
                        if f.kind != "intake":
                            news.append(f.received_at)
                            revised += f.revision > 1 and f.kind in ("action", "result")
        if n == 0:
            continue
        done = module._time(held[n]["done"])
        waits = sorted(round((done - t).total_seconds(), 1) for t in news)
        assert waits == sorted(s for s, k in held[n]["waits"] for _ in range(k)), line["record"][
            "at"
        ]
        assert held[n]["corrections"] == revised
        assert set(held[n]["age"]) == set(line["record"]["live"])
    told = operations(calm.folder, calm.clock())
    assert told.quantities["latency"].n == sum(k for m in held[1:] for _, k in m["waits"])
    assert told.projections == len(lines) and told.late == told.crashes == 0
    assert told.quantities["latency"].most <= max(m["bound"] for m in held)


def test_news_that_waited_too_long_is_counted_but_not_where_it_was_hindered(calm, tmp_path):
    folder = tmp_path / "s"
    shutil.copytree(calm.folder, folder)
    held = list(measures(folder))
    for n, (over, hindered) in {5: (0.05, False), 6: (0.2, False), 7: (9.0, True)}.items():
        held[n] |= {"hindered": hindered, "waits": [[held[n]["bound"] + over, 3]]}
    (folder / "measures.jsonl").write_text("".join(canonical(m) + "\n" for m in held))
    assert operations(folder, calm.clock()).late == 3


def test_a_start_after_a_stop_is_no_recovery(calm, tmp_path):
    folder = tmp_path / "s"
    shutil.copytree(calm.folder, folder)
    held = list(measures(folder))
    held[8] |= {"after": "stop", "waking": 30.0}
    held[9] |= {"after": "crash", "waking": 4.0}
    (folder / "measures.jsonl").write_text("".join(canonical(m) + "\n" for m in held))
    found = operations(folder, calm.clock()).quantities["recovery"]
    assert (found.n, found.most) == (1, 4.0)


def test_trouble_shows_in_the_figures(calm, rough):
    quiet, loud = (operations(d.folder, d.clock()) for d in (calm, rough))
    assert (
        loud.crashes == 4 == loud.quantities["recovery"].n and quiet.quantities["recovery"] is None
    )
    assert loud.quantities["age"].most > 1800 > 60 > quiet.quantities["age"].most
    assert loud.quantities["took"].most >= 20 and loud.quantities["polled"].most >= 3
    assert loud.hindered > quiet.hindered == 0 and loud.late == 0
    assert loud.quantities["unsettled"].most == 1
    later = operations(rough.folder, rough.clock(), since=rough.night.start + timedelta(hours=1))
    assert 0 < later.projections < loud.projections and later.since >= stamp(
        rough.night.start + timedelta(hours=1)
    )
    text = str(loud)
    assert "stopped" in text and "From news to a projection" in text


def test_measures_cut_short_are_passed_over_and_hold_up_nothing(tmp_path, night):
    folder = tmp_path / "s"
    with drill(folder, night) as made:
        made.run(5)
    n = len(measures(folder))
    assert damage(folder, "measures") and len(measures(folder)) == n
    with drill(folder, night) as made:
        made.run(6)
    assert len(measures(folder)) > n
    assert [m["at"] for m in measures(folder)] == sorted(m["at"] for m in measures(folder))


def test_the_page_holds_the_figures_and_asks_for_nothing(rough, tmp_path):
    told = operations(rough.folder, rough.clock())
    text = page(told, "A <b>night</b>")
    assert "__" not in text.split('<script type="application/json"')[0].split("</style>")[1]
    assert "<b>night" not in text and "http://" not in text.replace("http://www.w3.org", "")
    body = json.loads(text.split('id="data">')[1].split("</script>")[0])
    assert body["quantities"]["latency"]["p99"] == told.quantities["latency"].p99
    assert page(operations(tmp_path / "nothing"))
    out = tmp_path / "ops.html"
    assert main(["service", "figures", str(rough.folder), "--html", str(out)]) == 0
    assert out.read_text().startswith("<!doctype html>")


# What is played.


@pytest.mark.parametrize("seed", range(3))
def test_fifteen_at_once_is_every_team_once_and_no_two_sides_meet_twice(seed):
    night = stretch(Ledger(":memory:"), games=15, days=3, seed=seed)
    season = night.records.read(night.start - timedelta(minutes=1)).season
    games = [season.fixture(id) for id in night.games]
    days = {}
    for f in games:
        days.setdefault(f.starts, []).extend(f.sides)
    assert [len(set(v)) for v in days.values()] == [30, 30, 30]
    assert len({frozenset(f.sides) for f in games}) == 45
    assert not [f.id for f in season.fixtures if f.status == "unresolved"]
    made = Projector(night.records, night.provider, draws=20)
    for hours in (0, 25, 49):
        assert not made.at(night.start + timedelta(hours=hours)).refused


def test_there_are_no_more_games_than_teams_allow():
    provider = small(Ledger(":memory:")).provider
    for games, days in ((3, 1), (2, 9)):
        with pytest.raises(Unsupported, match="no team twice"):
            stretch(Ledger(":memory:"), games=games, days=days, season=synthetic.four(),
                    provider=provider)  # fmt: skip


def test_trouble_says_what_it_is():
    for bad in (dict(kind="rain", at=1), dict(kind="down", at=1, lasts=-1),
                dict(kind="killed", at=1, where="asleep")):  # fmt: skip
        with pytest.raises(ValueError):
            Trouble(**bad)
    assert str(TROUBLES[-1]).startswith("minute 126") and "status" in str(TROUBLES[-1])


# Not reading again what was read.


def test_what_is_kept_of_a_reading_is_what_a_new_one_finds(rough, night):
    """Forward as a service goes, back in time, and back to what a ledger held before."""
    own = rough.records(*rough._ledgers)
    marks = [own.watermarks()[0][0], own.watermarks()[0][1]]
    ends = night.start + timedelta(hours=3)
    asked = [(night.start + timedelta(minutes=m), None) for m in range(0, 180, 12)]
    asked += [(ends, None), (ends, ([marks[0], marks[1] // 2], None)), (ends, None)]
    asked += [
        (ends, ([marks[0], marks[1] * 2 // 3], None)),
        (night.start + timedelta(minutes=50), None),
    ]
    for at, pin in asked:
        fresh = rough.records(*rough._ledgers)
        assert fresh.sources[0].told is not own.sources[0].told
        one, two = own.read(at, pin), fresh.read(at, pin)
        assert one.season.id == two.season.id
        for id in night.games:
            assert one.actions(id) == two.actions(id) and one.board(id) == two.board(id), (at, pin)
        plain = replace(two.feeds[0], told=None)
        for id in night.games:
            assert plain.history(at, id) == one.feeds[0].history(at, id)
            looked = [f.available_at for f in plain.said(at, id, "intake")]
            assert plain.heard(at, id) == max(looked, default=None) == one.feeds[0].heard(at, id)


def test_another_ledger_never_answers_with_what_was_read_of_this_one(calm, rough, night):
    """Copying a source with another ledger in it starts with nothing kept."""
    first = calm.records(*calm._ledgers).sources[0]
    at = night.start + timedelta(hours=2)
    first.feed().said(at, night.games[0])
    other = replace(first, ledger=rough._ledgers[0], plays=rough._ledgers[1])
    assert not other.told._facts and first.told._facts
    assert other.feed().said(at, night.games[0]) != first.feed().said(at, night.games[0])


def test_no_more_is_kept_than_it_says(calm, night):
    source = calm.records(*calm._ledgers).sources[0]
    source.told.most = 2
    feed, at = source.feed(), night.end
    for kind in ("action", "intake", "scoreboard"):
        for id in (*night.games, "game-none"):
            feed.said(at, id, kind)
    assert len(source.told._facts) == 2 and all(k[0] != "game-none" for k in source.told._facts)


def test_as_many_records_need_not_be_the_same_ones():
    """Asked of an earlier time in a later ledger, or the other way round, the count can agree."""
    from statseye.core import Fact, Scope
    from statseye.engine.season.timeline import Source

    ledger, scope = Ledger(":memory:"), Scope("basketball", "x", "2027")
    at = lambda n: synthetic.START + timedelta(minutes=n)  # noqa: E731

    def said(n):
        return Fact(scope=scope, source="s", basis="recorded", event_id="g", kind="scoreboard",
                    subject=f"m{n}", revision=1, received_at=at(n), value={"home": n})  # fmt: skip

    ledger.append([said(1), said(3)], provenance={})
    first = ledger.watermark
    ledger.append([said(2)], provenance={})
    wants = {(3, first): [1, 3], (2, None): [1, 2], (3, None): [1, 2, 3], (2, first): [1]}
    for order in permutations(wants):
        source = Source(ledger, scope, "s")
        for minute, mark in order:
            found = source.feed((mark, None)).said(at(minute), "g", "scoreboard")
            assert [f.data["home"] for f in found] == wants[minute, mark], order


def test_a_scoreboard_that_moves_on_is_no_correction(tmp_path, monkeypatch):
    from test_engine_season_service import NOW, Supply, made

    from statseye.engine.season.timeline import Records

    with made(tmp_path / "s", Supply(asks=False)) as service:
        service.turn()
        told = [(NOW, "scoreboard", 2), (NOW, "action", 1), (NOW, "action", 2), (NOW, "result", 3)]
        monkeypatch.setattr(Records, "arrived", lambda *a: told)
        service.sleep(100)
        service.turn()
    assert measures(tmp_path / "s")[-1]["corrections"] == 2


def test_what_arrived_is_what_the_later_reading_has_and_the_earlier_had_not():
    """Dated after the cutoff though it was there, or added late though dated before it."""
    from statseye.core import Fact, Scope
    from statseye.engine.season.timeline import Records, Source

    ledger, scope = Ledger(":memory:"), Scope("basketball", "four", "2027")
    at = lambda n: synthetic.START + timedelta(minutes=n)  # noqa: E731

    def said(n):
        return Fact(scope=scope, source="s", basis="recorded", event_id="g", kind="scoreboard",
                    subject=f"m{n}", revision=1, received_at=at(n), value={"home": n})  # fmt: skip

    records = Records(synthetic.four().competition, [Source(ledger, scope, "s")])
    ledger.append([said(1), said(5)], provenance={})
    first = at(3), records.watermarks()
    ledger.append([said(2), said(6), said(9)], provenance={})
    second = at(7), records.watermarks()
    found = [when for when, _, _ in records.arrived(first, second)]
    assert found == [at(2), at(5), at(6)]
    assert [when for when, _, _ in records.arrived(None, first)] == [at(1)]
