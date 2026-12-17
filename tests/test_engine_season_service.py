"""A projector left running: killed at every write, failing, waiting, and asking nobody unasked."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from test_engine_season_timeline import GAME, Night
from test_engine_season_timeline import SCOPE as NIGHT_SCOPE

from statseye.core import Fact
from statseye.engine.chain import Chain
from statseye.engine.future import Unsupported
from statseye.engine.grammar import Action
from statseye.engine.intake import Intake
from statseye.engine.season import timeline
from statseye.engine.season.__main__ import main
from statseye.engine.season.service import (
    Busy,
    Kept,
    Pace,
    Permit,
    Replay,
    Service,
    Turned,
    incidents,
    look,
    rehearsal,
)
from statseye.ledger import Ledger

NOW = datetime(2026, 11, 4, 12, tzinfo=UTC)


class Killed(BaseException):
    """What a program that is killed does not live to catch."""


def night(folder, minutes=45, draws=40):
    service, when = rehearsal(folder, draws=draws)
    with service:
        service.run(when.start + timedelta(minutes=minutes))
    return service


def log(folder):
    lines = (folder / "projections" / "timeline.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


def told(folder):
    """What went wrong and when it was over, without the starts and stops."""
    return [i for i in incidents(folder) if i["about"] != "service"]


def ids(folder):
    return [line["id"] for line in log(folder)]


# Being killed.


@pytest.mark.parametrize("start, end", [(None, 0), (49, 59)], ids=["new", "around an alert"])
def test_killed_at_any_write_it_ends_as_if_it_never_was(tmp_path, monkeypatch, start, end):
    base, whole = tmp_path / "base", tmp_path / "whole"
    if start is None:
        base.mkdir()
    else:
        night(base, start)
    count, at = [0], [None]

    def counted(real):
        def write(*args, **how):
            count[0] += 1
            if count[0] != at[0]:
                return real(*args, **how)
            if at[0] % 2:
                real(*args, **how)  # Just after the write, or just before it.
            raise Killed

        return write

    monkeypatch.setattr(os, "fsync", counted(os.fsync))
    monkeypatch.setattr(os, "replace", counted(os.replace))
    monkeypatch.setattr(Ledger, "append", counted(Ledger.append))
    shutil.copytree(base, whole)
    night(whole, end)
    writes, right = count[0], ids(whole)
    assert writes > 20 and right
    assert (start is None) == (not told(whole))
    # The first of them only fills the recorded ledger, which is not the service's.
    for kill in range(2, writes + 1, 1 if start is None else 5):
        folder = tmp_path / f"killed-{kill}"
        shutil.copytree(base, folder)
        count[0], at[0] = 0, kill
        with pytest.raises(Killed):
            night(folder, end)
        at[0] = None
        night(folder, end)
        assert ids(folder) == right, kill
        assert told(folder) == told(whole), kill
        assert look(folder, NOW).state == "stopped"


def test_a_program_killed_by_the_system_is_taken_up_again(tmp_path):
    folder = tmp_path / "s"
    code = (
        "import sys, time; from datetime import timedelta\n"
        "from statseye.engine.season.service import rehearsal\n"
        "s, n = rehearsal(sys.argv[1], draws=40); move = s.sleep\n"
        "s.sleep = lambda x: (time.sleep(0.02), move(x))\n"
        "with s: s.run(n.end)\n"
    )
    program = subprocess.Popen([sys.executable, "-c", code, str(folder)])
    try:
        until = time.monotonic() + 60
        while (
            not (folder / "projections" / "timeline.jsonl").exists() or len(log_so_far(folder)) < 5
        ):
            assert program.poll() is None and time.monotonic() < until
            time.sleep(0.02)
        with pytest.raises(Busy):
            rehearsal(folder, draws=40)[0].__enter__()
        assert look(folder, at_of(folder)).state in ("ok", "degraded")
    finally:
        program.send_signal(signal.SIGKILL)
        program.wait()
    assert look(folder).state == "silent"
    night(folder)
    night(tmp_path / "whole")
    assert ids(folder) == ids(tmp_path / "whole")
    found = look(folder, NOW)
    assert (found.starts, found.crashes) == (2, 1)
    (back,) = [i for i in incidents(folder) if i["kind"] == "recovered"]
    assert "ended without a word" in back["why"]


def log_so_far(folder):
    raw = (folder / "projections" / "timeline.jsonl").read_bytes()
    return raw[: raw.rfind(b"\n") + 1].splitlines()


def at_of(folder):
    return datetime.fromisoformat(look(folder, NOW).status["beat"])


def test_stopping_in_the_middle_changes_nothing_either(tmp_path):
    night(tmp_path / "a", 20), night(tmp_path / "a", 45), night(tmp_path / "b", 45)
    assert ids(tmp_path / "a") == ids(tmp_path / "b")
    assert [i["kind"] for i in incidents(tmp_path / "a") if i["about"] == "service"] == [
        "started", "stopped", "started", "stopped",
    ]  # fmt: skip


def test_a_termination_signal_ends_the_turn_and_is_put_on_record(tmp_path):
    service, when = rehearsal(tmp_path / "s", draws=40)
    move, n = service.sleep, [0]

    def sleep(seconds):
        n[0] += 1
        if n[0] == 5:
            os.kill(os.getpid(), signal.SIGTERM)
        move(seconds)

    service.sleep, before = sleep, signal.getsignal(signal.SIGTERM)
    with service:
        service.run(when.end)
    assert n[0] == 5 and look(tmp_path / "s", NOW).state == "stopped"
    assert signal.getsignal(signal.SIGTERM) is before


def test_a_replay_tells_a_play_as_it_was_told_before_it_was_corrected(tmp_path):
    service, when = rehearsal(tmp_path / "s", draws=40)
    source = when.records.sources[0]
    end = when.end + timedelta(minutes=5)
    at = when.start - timedelta(minutes=5)
    revised = withdrawn = 0
    while at < end:
        service.supply.poll(at)
        own = list(service.supply.into.view(source.scope).at(at))
        assert own == list(source.ledger.view(source.scope).at(at))
        # At the very moment some record came, where there is one, or else a little later.
        later = [f.received_at for f in service.supply.facts if f.received_at > at]
        at = later[min(40, len(later) - 1)] if later else end
    for f in service.supply.facts:
        revised += f.revision > 1
        withdrawn += f.withdrawn
    assert revised
    other = Ledger(":memory:")
    other.append(service.supply.facts[3:5])
    with pytest.raises(ValueError, match="other than the start"):
        Replay(source.ledger, other, source.scope)


# Going wrong.


class Supply:
    """A source that is not there, which may be told to fail."""

    def __init__(self, name="espn", asks=True):
        self.name, self.asks, self.polls, self.bad = name, asks, [], False

    def poll(self, now):
        self.polls.append(now)
        if self.bad:
            raise OSError("no answer")
        return 0


def made(folder, supply=None, permit=None, pace=None, start=NOW, draws=20, provider=None):
    from statseye.engine.season import synthetic
    from statseye.engine.season.night import invented

    recorded = Ledger(":memory:")
    when = invented(recorded, synthetic.four(), games=2)
    clock = Turned(start)
    pace = pace or Pace(turn=10, gap=20, every=100, wait=10, most=60, silent=60)
    return Service(
        folder, lambda store: timeline.Projector(when.records, provider or when.provider,
                                                 draws=draws, store=store),
        supply=supply, permit=permit, pace=pace, clock=clock, sleep=clock.sleep,
    )  # fmt: skip


def test_it_waits_twice_as_long_after_each_failure_and_says_so_once(tmp_path):
    supply = Supply(asks=False)
    supply.bad = True
    service = made(tmp_path / "s", supply)
    with service:
        service.run(NOW + timedelta(seconds=260))
        gaps = [
            (b - a).total_seconds() for a, b in zip(supply.polls, supply.polls[1:], strict=False)
        ]
        assert gaps == [10, 20, 40, 60, 60, 60]
        found = look(tmp_path / "s", service.clock())
        assert found.state == "failing" and "no answer" in found.why[0]
        # The season is projected all the same.
        assert found.projections == 3 and found.latest is not None
        supply.bad = False
        service.run(service.clock() + timedelta(seconds=60))
        assert look(tmp_path / "s", service.clock()).state == "ok"
    assert [(i["kind"], i["about"]) for i in incidents(tmp_path / "s")] == [
        ("started", "service"), ("wrong", "supply"), ("over", "supply"), ("stopped", "service"),
    ]  # fmt: skip


def test_a_projector_that_fails_is_made_again_from_disk(tmp_path, monkeypatch):
    service = made(tmp_path / "s")
    add, bad = timeline.Store.add, [False]

    def full(self, entry):
        if bad[0]:
            raise OSError("no space left")
        return add(self, entry)

    monkeypatch.setattr(timeline.Store, "add", full)
    with service:
        service.turn()
        first = service.projector
        bad[0] = True
        service.sleep(100)
        assert service.turn() is None
        assert look(tmp_path / "s", service.clock()).state == "failing"
        bad[0] = False
        service.sleep(10)
        assert service.turn() is not None
        assert service.projector is not first
        # What was made and could not be written is not among them.
        assert [p.id for p in service.projector.projections] == ids(tmp_path / "s")
        assert len(ids(tmp_path / "s")) == 2


def test_silence_is_projected_too_and_nothing_is_projected_too_often(tmp_path):
    service = made(tmp_path / "s")
    with service:
        service.run(NOW + timedelta(seconds=300))
    times = [datetime.fromisoformat(line["record"]["at"]) for line in log(tmp_path / "s")]
    assert [(t - NOW).total_seconds() for t in times] == [0, 100, 200, 300]
    night(tmp_path / "n")
    times = [datetime.fromisoformat(line["record"]["at"]) for line in log(tmp_path / "n")]
    assert min((b - a).total_seconds() for a, b in zip(times, times[1:], strict=False)) == 60


def test_a_clock_that_goes_back_is_a_failure_and_not_a_projection(tmp_path):
    service = made(tmp_path / "s")
    with service:
        service.turn()
        service.sleep(-50)
        assert service.turn() is None
        assert "the last projection was later" in look(tmp_path / "s", service.clock()).why[0]


def test_what_is_flagged_is_an_alert_until_it_is_not(tmp_path):
    folder = tmp_path / "s"
    night(folder, minutes=170, draws=40)
    kinds = [(i["kind"], i["about"]) for i in told(folder)]
    assert kinds.count(("wrong", "quiet:game-11")) == kinds.count(("over", "quiet:game-11")) > 0
    assert kinds[-2:] == [("wrong", "blocked"), ("over", "blocked")]
    assert look(folder, NOW).refused == 1


def test_a_look_tells_silence_and_changes_nothing(tmp_path):
    folder = tmp_path / "s"
    assert look(folder, NOW).state == "none" and not folder.exists()
    service = made(folder)
    with service:
        service.turn()
        held = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        with (folder / "projections" / "timeline.jsonl").open("ab") as file:
            file.write(b'{"half')
        assert look(folder, NOW + timedelta(seconds=70)).state == "ok"
        quiet = look(folder, NOW + timedelta(seconds=71))
        assert quiet.state == "silent" and "0:01:11" in quiet.why[0] and not quiet.well
        log_ = folder / "projections" / "timeline.jsonl"
        assert log_.read_bytes() == held[log_] + b'{"half'
        log_.write_bytes(held[log_])
        assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == held
        json.dumps(quiet.to_dict())


def test_a_log_that_was_changed_is_noticed(tmp_path):
    night(tmp_path / "s", 20)
    path = tmp_path / "s" / "incidents.jsonl"
    path.write_text(path.read_text().replace('"started"', '"stopped"'))
    # Whoever looks is told, also of a service that was stopped, and it is not gone on from.
    found = look(tmp_path / "s")
    assert found.state == "failing" and "not what was written" in found.why[-1]
    with pytest.raises(ValueError, match="not what was written"):
        night(tmp_path / "s")


# Asking somebody.


def permit(**how):
    body = dict(source="espn", by="an owner", given=NOW, until=NOW + timedelta(seconds=200),
                seconds=30, purpose="a test")  # fmt: skip
    return Permit(**{**body, **how})


def test_nobody_is_asked_without_a_permit(tmp_path):
    supply = Supply()
    for given, why in (
        (None, "no permit"),
        (permit(source="other"), "for other, not for espn"),
        (permit(given=NOW + timedelta(seconds=1)), "begins on"),
        (permit(given=NOW - timedelta(days=2), until=NOW), "ran out"),
    ):
        with pytest.raises(Unsupported, match=why):
            made(tmp_path / "s", supply, given)
    del supply.asks
    with pytest.raises(Unsupported, match="no permit"):
        made(tmp_path / "s", supply)
    supply.asks = 0
    with pytest.raises(Unsupported, match="no permit"):
        made(tmp_path / "s", supply)
    assert not supply.polls and not (tmp_path / "s").exists()
    assert Kept.asks is False and Replay.asks is False


def test_a_permit_is_kept_to_also_across_restarts(tmp_path):
    supply = Supply()
    service = made(tmp_path / "s", supply, permit())
    with service:
        service.run(NOW + timedelta(seconds=50))
    assert [(t - NOW).total_seconds() for t in supply.polls] == [0, 30]
    again = made(tmp_path / "s", supply, permit(), start=NOW + timedelta(seconds=50))
    with again:
        again.run(NOW + timedelta(seconds=400))
        # It stopped asking when the permit ran out, and went on projecting.
        assert [(t - NOW).total_seconds() for t in supply.polls] == [0, 30, 60, 90, 120, 150, 180]
        found = look(tmp_path / "s", again.clock())
        assert found.state == "degraded" and "ran out" in found.why[0]
        assert datetime.fromisoformat(found.latest["at"]) >= NOW + timedelta(seconds=300)


def test_a_request_that_fails_or_kills_counts_as_one(tmp_path):
    class Deadly(Supply):
        def poll(self, now):
            super().poll(now)
            raise Killed

    supply = Deadly()
    for after, polls in ((0, 1), (10, 1), (29, 1), (30, 2)):
        service = made(tmp_path / "s", supply, permit(), start=NOW + timedelta(seconds=after))
        try:
            with service:
                service.turn()
        except Killed:
            pass
        assert len(supply.polls) == polls, after


def test_a_permit_is_read_from_a_file_and_must_be_whole(tmp_path):
    path = tmp_path / "permit.json"
    body = {"source": "espn", "by": "an owner", "given": "2026-11-04T12:00:00Z",
            "until": "2026-11-05T12:00:00Z", "seconds": 30, "purpose": "a test"}  # fmt: skip
    path.write_text(json.dumps(body))
    assert Permit.read(path) == permit(until=NOW + timedelta(days=1))
    for bad in ({"seconds": 0}, {"seconds": True}, {"seconds": "30"}, {"until": body["given"]},
                {"by": ""}, {"given": "2026-11-04"}, {"more": 1}):  # fmt: skip
        path.write_text(json.dumps({**body, **bad}))
        with pytest.raises(ValueError):
            Permit.read(path)
    del body["by"]
    path.write_text(json.dumps(body))
    with pytest.raises(ValueError, match="holds exactly"):
        Permit.read(path)


def test_a_pace_is_checked():
    for bad in ({"turn": 0}, {"wait": 700}, {"gap": -1}, {"most": float("nan")}):
        with pytest.raises(ValueError):
            Pace(**bad)


def test_the_command_rehearses_and_looks(tmp_path, capsys):
    folder = str(tmp_path / "s")
    assert main(["service", "look", folder]) == 1
    assert "no service" in capsys.readouterr().out
    assert main(["service", "rehearse", folder, "--minutes", "20", "--draws", "40", "--json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(["service", "rehearse", folder, "--minutes", "20", "--draws", "40", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["projections"] > first["projections"]
    assert main(["service", "incidents", folder]) == 0
    assert capsys.readouterr().out.count("started") == 2


# How late news may be.


class Brings(Supply):
    """Takes some time to answer, and brings an action dated when it arrived or a little after."""

    def __init__(self, night, clock, *, takes=0.0, ahead=0.0):
        super().__init__("local", asks=False)
        self.night, self.clock, self.takes, self.ahead, self.said = night, clock, takes, ahead, []

    def poll(self, now):
        super().poll(now)
        self.clock.sleep(self.takes)
        n, at = len(self.said), self.clock() + timedelta(seconds=self.ahead)
        rows = [Action(self.night.event, 1, "period_start", period=1, key="a")]
        rows += [Action(self.night.event, k + 2, "score", period=1, clock=700 - k, side="home",
                        points=2, key=f"b{k}") for k in range(n)]  # fmt: skip
        Intake(self.night.plays, NIGHT_SCOPE, "espn").take(GAME, rows, received=at)
        self.said.append(at)
        return 1


@pytest.mark.parametrize("takes", [0.0, 1.0, 7.0, 25.0])
@pytest.mark.parametrize("ahead", [0.0, 2.0, 12.0])
def test_all_that_comes_is_projected_within_the_time_that_is_promised(tmp_path, takes, ahead):
    """Also what was still on its way when a turn began, or is dated after it."""
    night = Night(tmp_path, night=False)
    clock = Turned(night.first.starts)
    supply = Brings(night, clock, takes=takes, ahead=ahead)
    pace = Pace(turn=5, gap=10, every=300)
    with Service(tmp_path / "s", lambda store: night.projector(store=store), supply=supply,
                 pace=pace, clock=clock, sleep=clock.sleep) as service:  # fmt: skip
        while len(supply.said) < 12:
            service.turn()
            clock.sleep(pace.turn)
        made = service.projector.projections
        for n, at in enumerate(supply.said[:-4]):
            first = next(p.at for p in made if p.at >= at)
            assert (first - at).total_seconds() <= pace.bound(poll=takes)
            assert night.records.read(first).actions(GAME)[0][n].key
            seen = next(p for p in made if p.at == first).record["live"][GAME]
            assert seen["actions"] >= n + 1
        # And nothing is projected for news there is none of.
        supply.poll = lambda now: 0
        clock.sleep(60)
        service.turn()
        count = len(made)
        for _ in range(20):
            clock.sleep(pace.turn)
            service.turn()
        assert len(made) == count
    night.close()


def test_news_from_another_program_is_seen_when_its_time_comes(tmp_path):
    """It is in the ledger already when a projection is made, and is dated a little later."""
    night = Night(tmp_path, night=False)
    clock = Turned(night.first.starts)
    with Service(tmp_path / "s", lambda store: night.projector(store=store), clock=clock,
                 sleep=clock.sleep) as service:  # fmt: skip
        start = [Action(night.event, 1, "period_start", period=1, key="a")]
        Intake(night.plays, NIGHT_SCOPE, "espn").take(
            GAME, start, received=clock() + timedelta(seconds=3)
        )
        assert service.turn().record["live"] == {}
        clock.sleep(11)
        assert GAME in service.turn().record["live"]
        clock.sleep(11)
        assert service.turn() is None
    night.close()


# Waiting on, across restarts.


def test_every_wait_goes_on_after_a_restart_as_if_there_had_been_none(tmp_path):
    """Restarted at every turn, it asks at the times it would have asked."""
    supply = Supply(asks=False)
    supply.bad = True
    for n in range(40):
        with made(tmp_path / "s", supply, start=NOW + timedelta(seconds=10 * n)) as service:
            service.turn()
            assert service.failed["supply"] == len(supply.polls)
            assert "no answer" in service.alerts["supply"]["why"]
    gaps = [(b - a).total_seconds() for a, b in zip(supply.polls, supply.polls[1:], strict=False)]
    assert gaps[:6] == [10, 20, 40, 60, 60, 60]
    assert [i["about"] for i in told(tmp_path / "s")] == ["supply"]


def test_a_wait_is_kept_however_the_program_ends(tmp_path, monkeypatch):
    """Killed before each write around a failure and around its end. It never asks early once the
    failure is on record, and tells of it once, and of its end once."""
    count, at = [0], [None]

    def counted(real):
        def write(*a, **k):
            count[0] += 1
            if count[0] == at[0]:
                raise Killed
            return real(*a, **k)

        return write

    monkeypatch.setattr(os, "replace", counted(os.replace))
    monkeypatch.setattr(Chain, "add", counted(Chain.add))
    pace = Pace(turn=5, wait=10, gap=1000, every=5000)

    def turns(folder, supply):
        with made(folder, supply, pace=pace) as service:
            service.turn()
            supply.bad = False
            service.sleep(10)
            service.turn()

    supply = Supply(asks=False)
    supply.bad = True
    turns(tmp_path / "whole", supply)
    writes = count[0]
    right = [(i["kind"], i["about"]) for i in told(tmp_path / "whole")]
    assert right == [("wrong", "supply"), ("over", "supply")] and writes > 8
    for kill in range(1, writes + 1):
        folder, supply = tmp_path / str(kill), Supply(asks=False)
        supply.bad = True
        count[0], at[0] = 0, kill
        with pytest.raises(Killed):
            turns(folder, supply)
        at[0] = None
        known, asked = bool(told(folder)), len(supply.polls)
        start = NOW + timedelta(seconds=1 if supply.bad else 12)
        with made(folder, supply, start=start, pace=pace) as service:
            assert bool(service.failed["supply"]) == ("supply" in service.alerts) or not supply.bad
            service.turn()
            if known and supply.bad:
                assert len(supply.polls) == asked, kill
            supply.bad = False
            for _ in range(2):
                service.sleep(10)
                service.turn()
        # Killed before it could say that it had failed, it may never know.
        heard = [(i["kind"], i["about"]) for i in told(folder)]
        assert heard == right or (not known and not heard), kill


def test_a_folder_half_made_is_made_whole_and_nobody_elses_is_touched(tmp_path):
    """Killed while it made the projections' folder, a service could never project there again."""
    for n, left in enumerate(([], ["seasons/"], ["seasons/", "about.json.part"])):
        folder = tmp_path / str(n)
        for name in left:
            folder.mkdir(exist_ok=True)
            (folder / name).mkdir() if name.endswith("/") else (folder / name).write_text('{"is')
        timeline.Store(folder).about({"made": "here"})
        assert timeline.Store(folder).lines() == []
    for n, other in enumerate(("notes.txt", "seasons/mine.npz")):
        path = tmp_path / f"other{n}" / other
        path.parent.mkdir(parents=True)
        path.write_text("mine")
        (tmp_path / f"other{n}" / "seasons").mkdir(exist_ok=True)
        with pytest.raises(ValueError, match="holds something else"):
            timeline.Store(tmp_path / f"other{n}")
        assert path.read_text() == "mine"


def test_what_a_killed_program_left_half_written_takes_no_room_for_good(tmp_path):
    with made(tmp_path / "s", pace=Pace(turn=5, gap=10, every=10)) as service:
        service.turn()
        left = tmp_path / "s" / "projections" / "seasons" / "gone.part"
        left.write_bytes(b"half")
        service.sleep(10)
        assert service.turn() is not None and not left.exists()


def test_a_failure_that_was_not_put_on_record_is_when_it_starts_again(tmp_path, monkeypatch):
    """The wait was written, and the program killed before the incident was."""
    supply, say = Supply(asks=False), Chain.add
    supply.bad = True

    def add(self, entry):
        if entry.get("kind") == "wrong":
            raise Killed
        return say(self, entry)

    with monkeypatch.context() as patch:
        patch.setattr(Chain, "add", add)
        with pytest.raises(Killed), made(tmp_path / "s", supply) as service:
            service.turn()
    assert not told(tmp_path / "s")
    with made(tmp_path / "s", supply, start=NOW + timedelta(seconds=1)) as service:
        service.turn()
        assert len(supply.polls) == 1
        assert "no answer" in told(tmp_path / "s")[0]["why"]


def test_news_is_looked_for_in_its_own_time_and_competition(tmp_path):
    night = Night(tmp_path, night=False)
    at, records = night.first.starts, night.records
    start = [Action(night.event, 1, "period_start", period=1, key="a")]
    Intake(night.plays, NIGHT_SCOPE, "espn").take(GAME, start, received=at)
    second = timedelta(seconds=1)
    assert records.between(at - second, at) and records.between(at - second, at + second)
    assert not records.between(at, at + second) and not records.between(
        at - 2 * second, at - second
    )
    later = at + timedelta(hours=1)
    night.plays.append([Fact(scope=replace(NIGHT_SCOPE, season="1999"), event_id="x", source="espn",
                             kind="result", revision=1, value={}, received_at=later)])  # fmt: skip
    assert not records.between(at, later)
    night.close()


def test_a_wait_is_never_longer_than_any_may_be(tmp_path):
    """Also where the clock was put back between the two."""
    supply = Supply(asks=False)
    supply.bad = True
    with made(tmp_path / "s", supply, start=NOW + timedelta(days=1)) as service:
        service.turn()
    with made(tmp_path / "s", supply, start=NOW) as service:
        service.sleep(61)
        service.turn()
    assert len(supply.polls) == 2
