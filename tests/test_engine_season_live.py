"""The season kept up to date on live nights: day lists brought in when they came, games joined
to the archive's, and a report of how each night went."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_engine_season_timeline import EXAMPLE

from statseye import Ledger
from statseye.engine import follow
from statseye.engine.follow import Response
from statseye.engine.future import EventKey, Unsupported
from statseye.engine.identity import Identity
from statseye.engine.season import live, synthetic
from statseye.engine.season.competition import REGULAR
from statseye.engine.season.live import Listed, listed
from statseye.engine.season.service import Pace, Turned, incidents, measures
from statseye.engine.season.story import Attacks
from statseye.engine.trajectory import Attack

NAMES = {"AB": "alder-bay", "BR": "brinmouth", "CO": "corran", "DU": "dunmere"}
HOUR = timedelta(hours=1)
SIX = datetime(2026, 11, 4, 23, tzinfo=UTC)
"""When the archive has game-06 begin: corran at home to brinmouth."""
FIRST, SECOND, THIRD = SIX - 11 * HOUR, SIX + 5 * HOUR, SIX + 11 * HOUR
"""When each day list arrived."""


def event(id, starts, home, away, *, state="pre", name="STATUS_SCHEDULED", score=None):
    sides = []
    for side, team, points in (("home", home, None), ("away", away, None)):
        if score is not None:
            points = str(score[0] if side == "home" else score[1])
        sides.append({"homeAway": side, "team": {"abbreviation": team}}
                     | ({} if points is None else {"score": points}))  # fmt: skip
    told = {"state": state, "name": name, "completed": state == "post" and name == "STATUS_FINAL"}
    return {
        "id": id,
        "date": starts.strftime("%Y-%m-%dT%H:%MZ"),
        "status": {"type": told},
        "competitions": [{"competitors": sides}],
    }


def scored(score):
    return event("9006", SIX, "CO", "BR", state="post", name="STATUS_FINAL", score=score)


LISTS = [
    (FIRST, [
        event("9006", SIX, "CO", "BR"),
        event("9007", SIX + 3 * 24 * HOUR, "BR", "AB", state="post", name="STATUS_POSTPONED"),
        # Three hours from the archive's start, and so still the same game.
        event("9008", SIX + 6 * 24 * HOUR - 3 * HOUR, "DU", "CO"),
        event("9050", SIX + 16 * 24 * HOUR, "CO", "BR"),
        event("9051", SIX, "ZZ", "AB"),
        # Thirteen hours from the archive's game-09, and so not it.
        event("9009", SIX + 9 * 24 * HOUR + 13 * HOUR, "CO", "AB"),
    ]),
    (SECOND, [scored((101, 99))]),
    # The source takes a point back the next morning.
    (THIRD, [scored((101, 98))]),
]  # fmt: skip


def write(keep, lists=LISTS):
    for at, events in lists:
        body = json.dumps({"events": events}).encode()
        answer = Response(body, at, "", None)
        day = f"{at:%Y%m%d}"
        told, now = (lambda url, a=answer: a), (lambda t=at: t)
        assert follow.ask_day(keep, day, fetch=told, clock=now) is answer


ARCHIVED = synthetic.four()


def provider():
    ids = synthetic.four().competition.ids
    return Attacks({t: Attack(0.39 - 0.01 * i, 0.12, 0.13) for i, t in enumerate(ids)}, home=0.015)


def made(tmp_path, *, lists=LISTS):
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True, exist_ok=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", lists)
    return live.make(
        tmp_path / "live", follower, synthetic.four(), team=NAMES.get,
        stage=lambda id, value: (REGULAR, True), provider=provider(),
    )  # fmt: skip


@pytest.fixture
def night(tmp_path):
    held = made(tmp_path)
    yield held
    held.close()


def test_a_day_list_is_read_game_by_game():
    body = {"events": [
        scored((101, 99)),
        event("2", SIX - HOUR, "AB", "DU", state="in", name="STATUS_IN_PROGRESS"),
        event("3", SIX, "AB", "DU", state="post", name="STATUS_CANCELED"),
        # Over, with a score that is not a number: it has begun, and its plays say the rest.
        event("4", SIX, "AB", "DU", state="post", name="STATUS_FINAL", score=("1o1", 99)),
        event("5", SIX, "AB", "DU", state="post", name="STATUS_SUSPENDED"),
        # Stopped part-way with a score: begun, not over.
        event("6", SIX, "AB", "DU", state="post", name="STATUS_SUSPENDED", score=(50, 48)),
        event("7", SIX, "AB", "DU", state="post", name="STATUS_FINAL", score=("-3", 99)),
        event("8", SIX, "AB", "DU", state="post", name="STATUS_FINAL", score=("007", 99)),
    ]}  # fmt: skip
    games = listed(body)
    assert [(g.id, g.status, g.score) for g in games] == [
        ("2", "started", None),
        ("3", "cancelled", None),
        ("4", "started", None),
        ("5", "started", None),
        ("6", "started", None),
        ("7", "started", None),
        ("8", "started", None),
        ("9006", "final", (101, 99)),
    ]
    final = games[-1]
    assert final.names == ("CO", "BR") and final.starts == SIX and not final.neutral
    assert final.schedule() == {
        "participants": ["CO", "BR"], "status": "final", "neutral": False,
        "starts_at": "2026-11-04T23:00:00.000000Z",
    }  # fmt: skip
    assert final.result() == {"score": {"CO": 101, "BR": 99}} and games[0].result() is None
    assert listed({}) == [] and Listed("x", None, ("A", "B"), "scheduled", None).schedule() == {
        "participants": ["A", "B"], "status": "scheduled", "neutral": False,
    }  # fmt: skip


def test_each_list_is_brought_in_when_it_arrived_and_joined_to_the_archive(night, tmp_path):
    supply = night.supply
    assert supply.poll(FIRST - timedelta(seconds=1)) == 0 and supply.joined == {}
    # Three listings and three judgments that a game of the source's is one of the archive's.
    assert supply.poll(FIRST) == 6
    assert supply.joined == {"9006": "game-06", "9007": "game-07", "9008": "game-08"}
    assert {id: x.why for id, x in supply.unjoined.items()} == {
        "9050": "the archive has no game of these sides, home and away, within twelve hours",
        "9051": "it names ZZ, AB, and not two known teams",
        "9009": "the archive has no game of these sides, home and away, within twelve hours",
    }
    # Brought in again, or by a supply started again on the same folder, nothing is written.
    assert supply.poll(FIRST) == 0
    again = live.make(
        tmp_path / "live", tmp_path / "follower", synthetic.four(), team=NAMES.get,
        stage=lambda id, value: (REGULAR, True), provider=provider(),
    )  # fmt: skip
    assert again.supply.joined == supply.joined and again.supply.poll(FIRST + HOUR) == 0
    again.close()
    season = night.records.read(FIRST).season
    # No game is added: the source's are the archive's, named as the source names them.
    assert len(season.fixtures) == 12
    six = season.fixture("9006")
    assert six.listed == (("espn", "9006"), ("archive", "game-06")) and six.status == "upcoming"
    assert season.fixture("9007").status == "postponed"
    # The source is preferred: its start is the one taken.
    assert season.fixture("9008").starts == SIX + 6 * 24 * HOUR - 3 * HOUR
    assert season.fixture("game-09").listed == (("archive", "game-09"),)
    with pytest.raises(ValueError, match="espn 9050 is none of the archive's games"):
        supply.stage("9050", {})
    # The judgment is in the registry, with what it rests on, from the time the list arrived.
    names = Identity(night.names, "four")
    key = lambda source, id: live._ref(night.supply.scope, source, id)  # noqa: E731
    assert names.at(FIRST).same(key("espn", "9006"), key("archive", "game-06"))
    assert not names.at(FIRST - timedelta(seconds=1)).same(
        key("espn", "9006"), key("archive", "game-06")
    )


def test_a_result_and_its_correction_come_in_as_new_revisions(night):
    assert night.supply.poll(THIRD) == 9
    seasons = {at: night.records.read(at).season for at in (FIRST, SECOND, THIRD)}
    six = {at: s.fixture("9006") for at, s in seasons.items()}
    assert six[FIRST].status == "upcoming" and six[FIRST].result is None
    assert (six[SECOND].status, six[SECOND].result.home, six[SECOND].result.away) == (
        "settled", 101, 99
    )  # fmt: skip
    assert (six[THIRD].result.home, six[THIRD].result.away) == (101, 98)
    held = list(night.season.view(night.supply.scope).changes(THIRD, event_id="9006"))
    assert [(f.kind, f.revision, f.received_at) for f in held] == [
        ("schedule", 1, FIRST),
        ("result", 1, SECOND),
        ("schedule", 2, SECOND),
        ("result", 2, THIRD),
    ]


def test_a_list_that_cannot_be_had_and_one_another_game_shares(tmp_path):
    lists = [(FIRST, [event("9006", SIX, "CO", "BR"), event("9106", SIX + HOUR, "CO", "BR")])]
    night = made(tmp_path, lists=lists)
    with (tmp_path / "follower" / "kept" / follow.DAYS).open("a") as log:
        log.write(json.dumps({"day": "20261105", "status": "failed", "asked": "x"}) + "\n")
    # The first takes the archive's game, and the second has none left to be.
    assert night.supply.poll(FIRST) == 2 and night.supply.joined == {"9006": "game-06"}
    assert night.supply.unjoined["9106"].why.startswith("the archive has no game of these sides")
    night.close()
    with pytest.raises(Unsupported, match="has no follow.sqlite yet"):
        live.make(tmp_path / "x", tmp_path / "nowhere", synthetic.four(), team=NAMES.get,
                  stage=None, provider=None)  # fmt: skip
    # An archive that has changed since the folder was made is refused.
    other = replace(synthetic.four(), cutoff=synthetic.four().cutoff + HOUR)
    with pytest.raises(Unsupported, match="not the one .* was made from"):
        live.make(tmp_path / "live", tmp_path / "follower", other, team=NAMES.get,
                  stage=None, provider=None)  # fmt: skip


def test_a_folder_names_the_forecast_it_was_made_with_and_is_opened_again(tmp_path):
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()

    def opened(name, archive=ARCHIVED, **more):
        live.make(tmp_path / name, follower, archive, team=NAMES.get, provider=provider(),
                  stage=lambda id, value: (REGULAR, True), **more).close()  # fmt: skip
        return (tmp_path / name / "archive.json").read_text()

    new, old = opened("new", forecast="doubted"), opened("old")
    assert json.loads(new) == json.loads(old) | {"forecast": "doubted"}
    assert "forecast" not in json.loads(old)
    # Opened again it is as it was, and still tied to the archive it was made from.
    assert opened("new", forecast="doubted") == new and opened("old") == old
    later = replace(ARCHIVED, cutoff=ARCHIVED.cutoff + HOUR)
    for name in ("new", "old"):
        with pytest.raises(Unsupported, match="not the one .* was made from"):
            opened(name, later)


def test_a_recorded_night_is_run_by_the_service_and_told_by_the_report(night, tmp_path):
    # The follower's plays of the game, as they came in.
    key = EventKey("basketball", "four", "2027", "9006")
    times = EXAMPLE.invented(night.plays, key, SIX)
    keep = tmp_path / "follower" / "kept"
    for n, at in enumerate(times):
        line = {"event": "9006", "asked": live.stamp(at - timedelta(seconds=1)),
                "received": live.stamp(at), "status": "taken", "inserted": 10,
                "corrected": {-3: 1, -2: 2, -1: 1}.get(n - len(times), 0),
                "final": n >= len(times) - 2}  # fmt: skip
        follow._append(keep / "polls.jsonl", line)
    clock = Turned(FIRST - HOUR / 2)
    pace = Pace(turn=60.0, gap=300.0, every=1800.0, wait=60.0, silent=600.0)
    service = live.service(night, draws=60, seed=3, pace=pace, clock=clock, sleep=clock.sleep)
    with service:
        service.run(THIRD + HOUR / 2)
    lines = measures(tmp_path / "live" / "service")
    assert lines and not any(x["refused"] for x in lines)
    assert {x["kind"] for x in incidents(tmp_path / "live" / "service")} >= {"started", "stopped"}
    found = live.report(tmp_path / "live", tmp_path / "follower")
    (one,) = found["nights"]
    assert one["night"] == "2026-11-04"
    game = one["games"]["9006"]
    assert (game["polls"], game["corrected"], game["ended"]) == (len(times), 4, True)
    # Only what was corrected after the answer that first had it over.
    assert game["statuses"] == {"taken": len(times)} and game["corrected after the end"] == 1
    assert one["lists"]["kept"] == 3 and one["lists"]["put off"] == {"9007": "postponed"}
    assert set(one["lists"]["none of the archive's"]) == {"9009", "9050", "9051"}
    run = one["service"]
    assert run["projections"] == len(lines) and run["refused"] == 0
    assert run["took"]["n"] == len(lines) and run["news waited beyond the bound"] == 0
    # The game was under way and then left the live list, alone.
    assert run["games left the live list together"] == {1: 1}
    said = live.text(found)
    assert said.startswith("2026-11-04: 1 games followed, 1 to their end")
    assert "9050 (BR at CO) is none of the archive's games, and was left out" in said
    assert "9007 is postponed" in said
    assert live.night_of(datetime(2026, 11, 5, 10, 59, tzinfo=UTC), live_zone()).isoformat() == (
        "2026-11-04"
    )


def live_zone():
    from statseye.engine.season.night import ZONE

    return ZONE


def test_the_command_runs_and_tells_a_night(night, tmp_path, capsys):
    from statseye.engine.season.__main__ import main

    folder, follower = tmp_path / "live", tmp_path / "follower"
    clock = Turned(FIRST)
    service = live.service(night, draws=40, seed=3, clock=clock, sleep=clock.sleep)
    with service:
        service.run(FIRST + HOUR)
    asked = ["live", "report", str(folder), "--follower", str(follower)]
    assert main(asked) == 0
    assert capsys.readouterr().out.startswith("2026-11-04: 0 games followed")
    assert main([*asked, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["nights"][0]["lists"]["kept"] == 3
    # Looked at long after, it has been silent: it was stopped.
    assert main(["live", "look", str(folder), "--follower", str(follower)]) == 1
    assert capsys.readouterr().out.startswith("stopped")
    assert main(["live", "run", str(tmp_path / "x"), "--follower", str(tmp_path / "no")]) == 2
    assert "has no follow.sqlite yet" in capsys.readouterr().err


def test_the_command_goes_on_with_a_folder_by_its_own_forecast(tmp_path, capsys, monkeypatch):
    from statseye.engine.season import nba, places
    from statseye.engine.season import night as archive
    from statseye.engine.season.__main__ import main

    made(tmp_path).close()  # As begun before there was a choice: it names no forecast.
    ran = []

    class Service:
        def __init__(self, night, **_):
            self.provider = night.provider

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def run(self, until):
            ran.append(self.provider)

    monkeypatch.setattr(nba, "archive", lambda *_: synthetic.four())
    monkeypatch.setattr(archive, "_team", NAMES.get)
    monkeypatch.setattr(live, "service", Service)
    follower = str(tmp_path / "follower")
    for name, more, provider in (("live", [], places.learned), ("live", ["--exact"], places.learned),
                                 ("new", [], places.unsure), ("new", [], places.unsure),
                                 ("exact", ["--exact"], places.learned),
                                 ("exact", [], places.learned)):  # fmt: skip
        asked = ["live", "run", str(tmp_path / name), "--follower", follower, "--year", "2027"]
        assert main([*asked, *more]) == 0 and ran.pop() is provider
        (*_, last) = follow._lines(tmp_path / name / live.STARTS)
        assert last["settings"]["folder"] == str(tmp_path / name)
        assert last["settings"]["exact"] == bool(more)
    asked[2] = str(tmp_path / "new")
    assert main([*asked, "--exact"]) == 2 and not ran
    assert "was begun with the doubt about each team kept" in capsys.readouterr().err


def test_two_of_the_archive_s_games_near_one_listed_join_neither(tmp_path):
    archive = synthetic.four()
    six = archive.fixture("game-06")
    twin = replace(six, id="game-06b", starts=six.starts + 6 * HOUR)
    archive = replace(archive, fixtures=(*archive.fixtures, twin))
    keep = tmp_path / "kept"
    write(keep, [(FIRST, [event("9006", SIX + 3 * HOUR, "CO", "BR")])])
    with Ledger(tmp_path / "s.sqlite") as ledger, Ledger(tmp_path / "i.sqlite") as names:
        identity = Identity(names, "four")
        live._archived(ledger, identity, archive, live.Scope("basketball", "four", "2027"))
        supply = live.Followed(
            keep, ledger, identity, archive, live.Scope("basketball", "four", "2027"),
            team=NAMES.get, stage=None,
        )  # fmt: skip
        assert supply.poll(FIRST) == 0 and supply.joined == {}
        assert supply.unjoined["9006"].why == "two of the archive's games could be it"
        # A later list joins a game, and states only the names not stated before.
        before = names.watermark
        write(keep, [(SECOND, [event("9007", SIX + 3 * 24 * HOUR, "BR", "AB"),
                               event("9008", SIX + 6 * 24 * HOUR, "DU", "CO")])])  # fmt: skip
        assert supply.poll(SECOND) == 4 and names.watermark == before + 1
        statements = names._db.execute(
            "SELECT count(*) FROM facts WHERE batch > ?", (before,)
        ).fetchone()[0]
        # Nothing was joined before, so each of the four names is stated once, and each game.
        assert statements == 4 + 2
        write(keep, [(THIRD, [event("9010", SIX + 12 * 24 * HOUR, "DU", "BR")])])
        assert supply.poll(THIRD) == 2
        added = names._db.execute(
            "SELECT count(*) FROM facts WHERE batch > ?", (before + 1,)
        ).fetchone()[0]
        # DU and BR were stated already, so only the game is.
        assert added == 1


def test_games_that_leave_the_live_list_together_are_counted_together():
    live_now = lambda *ids: {"live": dict.fromkeys(ids, {}), "flags": [], "refused": None}  # noqa: E731
    records = [live_now(), live_now("a"), live_now("a", "b"), live_now(), live_now("c")]
    told = live._service([], [], records)
    # a and b began apart and ended together. c began and has not ended.
    assert told["games left the live list together"] == {2: 1}
    assert told["projections"] == 5 and told["took"] is None and told["refused"] == 0
    waited = live._service([{"took": 1.0, "waits": [[3.0, 2], [50.0, 1]], "bound": 40.0},
                            {"took": 2.0, "waits": [[60.0, 1]], "bound": 40.0, "hindered": True}],
                           [], [])  # fmt: skip
    # Beyond the bound only where nothing hindered the service.
    assert waited["news waited beyond the bound"] == 1 and waited["news waited"]["n"] == 4
    assert waited["took"] == {"n": 2, "median": 1.5, "p95": 2.0, "most": 2.0}


# What is written, and what is not, when writing fails or the service starts again.


def _held(n) -> tuple:
    """What a night's own ledgers hold: every fact of the source's, and every registry statement."""
    facts = [f.to_dict() for f in n.season.view(n.supply.scope).changes(live._EVER)
             if f.source == live.SOURCE]  # fmt: skip
    # Every statement in the registry, whatever it is about, in the order written.
    statements = [row for row in n.names._db.execute(
        "SELECT scope, event, source, kind, revision, available, hash FROM facts "
        "ORDER BY batch, rowid")]  # fmt: skip
    return facts, statements


@pytest.fixture
def straight(tmp_path):
    """What a night comes to with nothing going wrong."""
    n = made(tmp_path / "straight")
    try:
        n.supply.poll(THIRD)
        return _held(n), n.season.watermark, n.names.watermark
    finally:
        n.close()


@pytest.mark.parametrize("where", ["registry", "ledger", "after both"])
def test_a_list_whose_writing_fails_is_brought_again_whole(tmp_path, monkeypatch, straight, where):
    n = made(tmp_path)
    original, failed = Ledger.append, []

    def fail(self, *a, **kw):
        # The registry is written first, then the ledger.
        if not failed and (where == "registry") == (self is n.names):
            if where == "after both":
                original(self, *a, **kw)
            failed.append(where)
            raise OSError("the disk went away")
        return original(self, *a, **kw)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(Ledger, "append", fail)
            with pytest.raises(OSError):
                n.supply.poll(FIRST)
        assert failed == [where]
        # Brought again in the same program, it comes to what it would have.
        n.supply.poll(THIRD)
        assert (_held(n), n.season.watermark, n.names.watermark) == straight
    finally:
        n.close()


@pytest.mark.parametrize("where", ["registry", "ledger", "after both"])
def test_a_program_that_dies_while_writing_is_started_again_whole(tmp_path, straight, where):
    n = made(tmp_path)
    original, failed = Ledger.append, []

    def die(self, *a, **kw):
        if not failed and (where == "registry") == (self is n.names):
            if where == "after both":
                original(self, *a, **kw)
            failed.append(where)
            raise SystemExit("killed")
        return original(self, *a, **kw)

    try:
        Ledger.append = die
        with pytest.raises(SystemExit):
            n.supply.poll(FIRST)
    finally:
        Ledger.append = original
        n.close()
    # A new program, with nothing of the old one but its files.
    n = made(tmp_path, lists=[])
    try:
        n.supply.poll(THIRD)
        assert (_held(n), n.season.watermark, n.names.watermark) == straight
    finally:
        n.close()


def test_started_again_twice_nothing_is_written_again(tmp_path):
    n = made(tmp_path)
    try:
        n.supply.poll(THIRD)
        held, marks = _held(n), (n.season.watermark, n.names.watermark)
        then = n.records.read(SECOND).season.fixture("9006").result
    finally:
        n.close()
    for _ in range(2):
        n = made(tmp_path, lists=[])
        try:
            assert n.supply.poll(THIRD) == 0 and n.supply.late == []
            assert (_held(n), (n.season.watermark, n.names.watermark)) == (held, marks)
            # What was read of the past is read the same.
            assert n.records.read(SECOND).season.fixture("9006").result == then
            assert (then.home, then.away) == (101, 99)
        finally:
            n.close()


def test_the_same_bytes_after_a_correction_say_it_again(tmp_path):
    # The first word, the correction, then the first word once more: three revisions.
    lists = [(FIRST, [event("9006", SIX, "CO", "BR")]), (SECOND, [scored((101, 99))]),
             (SECOND + HOUR, [scored((101, 98))]), (THIRD, [scored((101, 99))])]  # fmt: skip
    n = made(tmp_path, lists=lists)
    try:
        n.supply.poll(THIRD)
        results = [f for f in n.season.view(n.supply.scope).changes(live._EVER, kind="result")]
        assert [(f.revision, f.data["score"]["CO"] - f.data["score"]["BR"]) for f in results] == [
            (1, 2), (2, 3), (3, 2)]  # fmt: skip
    finally:
        n.close()


def test_a_list_that_turns_up_after_a_later_one_is_passed_over(tmp_path):
    n = made(tmp_path)
    try:
        n.supply.poll(THIRD)
        mark = n.season.watermark
        # One asked between the second and third, whose line is written only now.
        write(tmp_path / "follower" / "kept", [(SECOND + HOUR, [scored((90, 80))])])
        assert n.supply.poll(THIRD + HOUR) == 0 and n.season.watermark == mark
        assert [at for at, _ in n.supply.late] == [SECOND + HOUR]
        game = n.records.read(THIRD + HOUR).season.fixture("9006").result
        assert (game.home, game.away) == (101, 98)
    finally:
        n.close()


def _reopened(score=None, *, state="in", name="STATUS_IN_PROGRESS", id="9006", starts=SIX,
              home="CO", away="BR"):  # fmt: skip
    return event(id, starts, home, away, state=state, name=name, score=score)


def test_a_game_the_source_reopens_has_no_result_until_it_is_over_again(tmp_path):
    lists = [(FIRST, [event("9006", SIX, "CO", "BR")]), (SECOND, [scored((101, 99))]),
             (SECOND + HOUR, [_reopened()]), (THIRD, [scored((103, 99))])]  # fmt: skip
    n = made(tmp_path, lists=lists)
    try:
        n.supply.poll(THIRD)

        def at(when):
            return n.records.read(when).season.fixture("9006")

        assert (at(SECOND).result.home, at(SECOND).result.away) == (101, 99)
        assert at(SECOND + HOUR).result is None and at(SECOND + HOUR).status == "in_progress"
        assert (at(THIRD).result.home, at(THIRD).result.away) == (103, 99)
        results = list(n.season.view(n.supply.scope).changes(live._EVER, kind="result"))
        assert [(f.revision, f.withdrawn) for f in results] == [(1, False), (2, True), (3, False)]
    finally:
        n.close()


def test_a_final_with_a_score_that_cannot_be_read_keeps_the_result(tmp_path):
    unreadable = scored((101, 99))
    unreadable["competitions"][0]["competitors"][0]["score"] = "1O1"
    lists = [(FIRST, [event("9006", SIX, "CO", "BR")]), (SECOND, [scored((101, 99))]),
             (THIRD, [unreadable])]  # fmt: skip
    (game,) = listed({"events": [unreadable]})
    assert (game.status, game.unread, game.reopens) == ("started", True, False)
    n = made(tmp_path, lists=lists)
    try:
        n.supply.poll(THIRD)
        result = n.records.read(THIRD).season.fixture("9006").result
        assert (result.home, result.away) == (101, 99)
    finally:
        n.close()
    # Put off, called off or scheduled again, it is not over either.
    for state, name in (("post", "STATUS_POSTPONED"), ("post", "STATUS_CANCELED"),
                        ("pre", "STATUS_SCHEDULED")):  # fmt: skip
        (game,) = listed({"events": [_reopened(state=state, name=name)]})
        assert game.reopens and not game.unread


def test_a_game_the_source_reopens_keeps_the_archive_s_later_word(tmp_path):
    five = SIX - 3 * 24 * HOUR
    lists = [(five + 3 * HOUR, [_reopened((93, 104), state="post", name="STATUS_FINAL",
                                          id="9005", starts=five, home="DU", away="AB")]),
             (five + 5 * HOUR, [_reopened(id="9005", starts=five, home="DU", away="AB")])]  # fmt: skip
    n = made(tmp_path, lists=lists)
    try:
        n.supply.poll(five + 20 * HOUR)

        def at(when):
            (game,) = [f for f in n.records.read(when).season.fixtures
                       if ("archive", "game-05") in f.listed]  # fmt: skip
            return game

        assert (at(five + 4 * HOUR).result.home, at(five + 4 * HOUR).result.away) == (93, 104)
        # The source has it under way again, and its word stands over the archive's earlier one.
        assert at(five + 6 * HOUR).result is None
        # The archive's own result, known twelve hours after the start, is later still.
        assert (at(five + 13 * HOUR).result.home, at(five + 13 * HOUR).result.away) == (93, 104)
    finally:
        n.close()


def test_the_report_counts_alerts_once_and_says_how_each_program_began(night, tmp_path):
    said = [
        {"at": "a", "kind": "started", "about": "service", "why": ""},
        {"at": "b", "kind": "wrong", "about": "differs:9006", "why": "98-90"},
        {"at": "c", "kind": "wrong", "about": "late:9007", "why": ""},
        {"at": "d", "kind": "over", "about": "differs:9006", "why": ""},
        {"at": "e", "kind": "stopped", "about": "service", "why": ""},
        {"at": "f", "kind": "started", "about": "service", "why": ""},
        {"at": "g", "kind": "recovered", "about": "service", "why": "it ended without a word"},
    ]
    # One alert open across three projections is three flags and one alert.
    records = [{"flags": [["differs", "9006"]], "refused": None, "live": {}}] * 3
    run = live._service([], said, records)
    assert run["flags"] == {"differs": 3} and run["alerts opened"] == {"differs": 1, "late": 1}
    assert run["service starts"] == {"first": 1, "after a stop": 1, "after a crash": 1}
    # Each start of a program says when, with which code and settings.
    folder, kept = tmp_path / "live", tmp_path / "follower" / "kept"
    line = live.started(folder, SIX, draws=4000, cache=None)
    from statseye.engine import version

    assert line["code"] == version.code() and line["settings"] == {"draws": 4000, "cache": None}
    follow._append(kept / follow.STARTS, {"at": live.stamp(SIX + HOUR), **version.running(),
                                          "settings": {"interval": 30}})  # fmt: skip
    found = live.report(folder, tmp_path / "follower")
    (one,) = found["nights"]
    began = one["programs"]
    assert [x["at"] for x in began["service"]] == [live.stamp(SIX)]
    assert began["follower"][0]["settings"] == {"interval": 30}
    told = live.text(found)
    assert f"the service began at {live.stamp(SIX)}: code {version.code()[:12]}" in told
    assert "the follower began at" in told


def test_two_lists_that_arrived_at_once_are_told_apart_after_a_restart(tmp_path):
    lists = [(FIRST, [event("9006", SIX, "CO", "BR")]), (SECOND, [scored((101, 99))]),
             (SECOND, [scored((101, 98))])]  # fmt: skip
    n = made(tmp_path, lists=lists)
    try:
        n.supply.poll(THIRD)
        held, mark = _held(n), n.season.watermark
    finally:
        n.close()
    n = made(tmp_path, lists=[])
    try:
        assert n.supply.poll(THIRD) == 0 and (_held(n), n.season.watermark) == (held, mark)
    finally:
        n.close()


def test_a_ledger_the_earlier_importer_wrote_is_not_written_again(tmp_path, monkeypatch):
    # Before v2.23.1 a batch named its list, but not when the list arrived.
    original = Ledger.append

    def earlier(self, facts, *, provenance=None):
        if provenance and provenance.get("writer") == live.WRITER:
            provenance = {k: v for k, v in provenance.items() if k != "received"}
        return original(self, facts, provenance=provenance)

    with monkeypatch.context() as patch:
        patch.setattr(Ledger, "append", earlier)
        n = made(tmp_path)
        try:
            n.supply.poll(THIRD)
            held, marks = _held(n), (n.season.watermark, n.names.watermark)
        finally:
            n.close()
    n = made(tmp_path, lists=[])
    try:
        assert n.supply.poll(THIRD) == 0
        assert (_held(n), (n.season.watermark, n.names.watermark)) == (held, marks)
    finally:
        n.close()


KILLED = """
import os, sys
sys.path.insert(0, sys.argv[2])
from pathlib import Path
from statseye import Ledger
from test_engine_season_live import THIRD, made

where, n = sys.argv[3], made(Path(sys.argv[1]))
original = Ledger.append

def die(self, *a, **kw):
    if (where == "registry") == (self is n.names):
        if where == "after both":
            original(self, *a, **kw)
        os._exit(9)  # Nothing is closed, flushed or caught.
    return original(self, *a, **kw)

Ledger.append = die
n.supply.poll(THIRD)
"""


@pytest.mark.parametrize("where", ["registry", "ledger", "after both"])
def test_a_program_killed_while_writing_leaves_what_a_new_one_finishes(tmp_path, straight, where):
    import subprocess
    import sys

    tests = Path(__file__).parent
    done = subprocess.run([sys.executable, "-c", KILLED, str(tmp_path), str(tests), where],
                          capture_output=True, text=True, timeout=120)  # fmt: skip
    assert done.returncode == 9, done.stderr
    n = made(tmp_path, lists=[])
    try:
        n.supply.poll(THIRD)
        assert (_held(n), n.season.watermark, n.names.watermark) == straight
    finally:
        n.close()
