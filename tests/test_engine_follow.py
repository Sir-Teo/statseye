"""Following a live source: each answer taken with the time it arrived, and nothing made up.

Nothing here touches a network. The source is a script of answers and
failures, and the clock is one the test advances.
"""

import ast
import gzip
import hashlib
import json
import os
from datetime import timedelta
from email.utils import format_datetime
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import URLError

import pytest

pytest.importorskip("numpy")
from dataclasses import replace

from test_engine_grammar import SECOND, T, espn, summary

from statseye import Ledger
from statseye.core import Scope, stamp
from statseye.engine import EventKey
from statseye.engine import follow as module
from statseye.engine.follow import (
    Follower,
    Polled,
    Response,
    espn_games,
    espn_scoreboard,
    espn_summary,
    get,
    kept,
    polls,
    retake,
)
from statseye.engine.grammar import Action, current, reduce
from statseye.engine.intake import BOARD, Intake, Shrunk
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.translate import espn_basketball, espn_board

GAME = EventKey("basketball", "nba", "2027", "g1")
SCOPE = (
    espn_basketball(summary([espn(4, "Jumpball", 1, "12:00", 0, team="18")]), GAME, keys=True)[0]
    .fact("espn")
    .scope
)
URL = "https://source.test/summary?event=401"
PLAYS = [
    espn(4, "Jumpball", 1, "12:00", 0, team="18"),
    espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=2, shot=True),
    espn(15, "End Period", 1, "0:00", 700),
    espn(16, "Jump Shot", 2, "11:00", 800, team="5", value=3, shot=True),
    espn(17, "End Period", 2, "0:00", 1500),
    espn(18, "Jump Shot", 3, "10:00", 1600, team="18", value=2, shot=True),
    espn(19, "End Period", 3, "0:00", 2200),
    espn(20, "Jump Shot", 4, "9:00", 2300, team="18", value=3, shot=True),
    espn(21, "End Period", 4, "0:00", 2900),
    espn(22, "End Game", 4, "0:00", 2901),
]
"""A whole game: 7-3 to the home side."""
START = T + timedelta(hours=1)


def shown(plays) -> bytes:
    return json.dumps(summary(plays)).encode()


def translate(body, event):
    return espn_basketball(body, event, keys=True)


class Source:
    """A scripted source and a clock that moves a second each time it is read."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.ticks = 0
        self.asked = []

    def clock(self):
        self.ticks += 1
        return START + self.ticks * SECOND

    def fetch(self, url):
        self.asked.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        # The source's own time runs five minutes behind, and is never the receipt time.
        served = START - timedelta(minutes=5)
        return Response(answer, self.clock(), url, served)


def held(db, until, event=GAME):
    found = db.view(SCOPE).changes(until, kind="action", event_id=event.event_id)
    return [Action.of(f) for f in found]


def test_each_answer_is_kept_and_taken_with_the_time_it_arrived(tmp_path):
    corrected = [dict(p) for p in PLAYS[:5]]
    corrected[1] = espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=3, shot=True)
    del corrected[0]
    source = Source(
        shown(PLAYS[:3]),
        shown(PLAYS[:3]),
        URLError("no route to host"),
        b"<html>Service Unavailable</html>",
        json.dumps({"plays": []}).encode(),
        shown(corrected),
        TimeoutError("timed out"),
        IncompleteRead(b"{", 400),
    )
    keep = tmp_path / "kept"
    with Ledger(tmp_path / "follow.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, keep=keep, clock=source.clock
        )
        first = follower.poll(GAME, URL)
        # Asked at one second, arrived at two: the receipt time is the arrival.
        assert (first.asked, first.received) == (START + SECOND, START + 2 * SECOND)
        assert (first.status, first.taken.inserted, first.changed) == ("taken", 4, 4)
        assert first.sha256 == hashlib.sha256(shown(PLAYS[:3])).hexdigest()
        assert first.size == len(shown(PLAYS[:3])) and first.final is None
        facts = list(db.view(SCOPE).changes(START + timedelta(hours=1)))
        assert {f.received_at for f in facts} == {first.received}
        assert all(f.basis == "recorded" for f in facts)
        # A reading bounded before the answer arrived has none of it.
        assert held(db, START + SECOND) == []
        assert reduce(BASKETBALL_RULES, held(db, first.received)).home == 2
        os.utime(keep / "raw" / f"{first.sha256}.gz", ns=(10**18, 10**18))
        written = 10**18
        # The same list again writes no action.
        again = follower.poll(GAME, URL)
        assert (again.status, again.changed, again.taken.unchanged) == ("taken", 0, 4)
        assert again.received == START + 4 * SECOND and again.sha256 == first.sha256
        assert not [
            f
            for f in db.view(SCOPE).changes(again.received)
            if f.received_at == again.received and f.kind == "action"
        ]
        mark = db.watermark
        # The bytes were already kept under that name, and are not written again.
        assert os.stat(keep / "raw" / f"{first.sha256}.gz").st_mtime_ns == written
        # No answer: no receipt, and nothing for the ledger.
        failed = follower.poll(GAME, URL)
        assert (failed.status, failed.received, failed.sha256) == ("failed", None, None)
        assert failed.error == "URLError: <urlopen error no route to host>"
        assert db.watermark == mark and failed.taken is None and failed.changed == 0
        # An answer that is no play list is kept and not taken, whatever is wrong with it.
        page = follower.poll(GAME, URL)
        assert (page.status, page.taken) == ("unreadable", None) and db.watermark == mark
        assert page.error.startswith("JSONDecodeError") and page.received is not None
        assert follower.kept(page.sha256) == b"<html>Service Unavailable</html>"
        bare = follower.poll(GAME, URL)
        assert (bare.status, bare.error) == ("unreadable", "KeyError: 'header'")
        assert db.watermark == mark
        # The source rewrites one play and drops another.
        late = follower.poll(GAME, URL)
        # The inferred start of the period takes its time from the first play, so it
        # is corrected too.
        assert (late.status, late.taken.corrected, late.taken.withdrawn) == ("taken", 2, 1)
        assert late.taken.inserted == 3 and late.received == START + 12 * SECOND
        assert reduce(BASKETBALL_RULES, held(db, late.received)).home == 3
        # What was known before the correction arrived is still what it was.
        assert reduce(BASKETBALL_RULES, held(db, again.received)).home == 2
        assert follower.poll(GAME, URL).error == "TimeoutError: timed out"
        # A connection that drops part-way through the answer is a failed poll too.
        cut = follower.poll(GAME, URL)
        assert (cut.status, cut.received, db.watermark) == ("failed", None, late.taken.watermark)
        assert cut.error.startswith("IncompleteRead")
        # Every receipt time in the ledger is one at which an answer arrived.
        times = {f.received_at for f in db.view(SCOPE).changes(START + timedelta(hours=1))}
        assert times <= {first.received, again.received, late.received} and len(times) >= 2
        # Each batch in the ledger names the bytes it came from and where they were asked for.
        assert len(follower.intake.taken("g1")) == 3
        notes = [batch["provenance"] for batch in db.batches()]
        assert [note["sha256"] for note in notes] == [first.sha256, again.sha256, late.sha256]
        assert all(note["url"] == URL and note["bytes"] > 0 for note in notes)
        # The source's own time is kept beside the receipt time and never stands in for it.
        assert {note["served_at"] for note in notes} == {"2026-11-01T23:55:00.000000Z"}
        assert {note["received_at"] for note in notes} == {
            stamp(p.received) for p in (first, again, late)
        }
        # Every answer that arrived is on disk once under its own SHA-256.
        stored = sorted(p.name for p in (keep / "raw").iterdir())
        digests = {hashlib.sha256(b).hexdigest() for b in (shown(PLAYS[:3]), shown(corrected))}
        digests |= {page.sha256, bare.sha256}
        assert stored == sorted(f"{d}.gz" for d in digests) and len(stored) == 4
        assert follower.kept(first.sha256) == shown(PLAYS[:3])
        # Every poll left a line, the failures too.
        lines = [json.loads(line) for line in (keep / "polls.jsonl").read_text().splitlines()]
        assert [line["status"] for line in lines] == [
            "taken",
            "taken",
            "failed",
            "unreadable",
            "unreadable",
            "taken",
            "failed",
            "failed",
        ]
        assert all(line["url"] == URL and line["event"] == "g1" for line in lines)
        assert "received" not in lines[2] and lines[5]["corrected"] == 2
        assert lines[0]["sha256"] == first.sha256 and lines[0]["bytes"] == first.size
        assert first.to_dict()["received"].startswith("2026-11-02T00:00:02")
        # Kept bytes that are no longer what they are named for are refused.
        path = keep / "raw" / f"{first.sha256}.gz"
        path.write_bytes(gzip.compress(b"other"))
        with pytest.raises(ValueError, match="is not the bytes it is named for"):
            follower.kept(first.sha256)
    assert source.asked == [URL] * 8


def test_a_game_is_followed_until_it_has_ended_and_its_plays_stop_changing(tmp_path):
    amended = [dict(p) for p in PLAYS]
    amended[7] = espn(20, "Jump Shot", 4, "9:00", 2300, team="18", value=2, shot=True)
    source = Source(
        shown(PLAYS[:4]),
        URLError("down"),
        URLError("down"),
        URLError("down"),
        shown(PLAYS[:8]),
        shown(PLAYS),
        shown(PLAYS),
        # A correction after the end starts the count of quiet polls again.
        shown(amended),
        shown(amended),
        b"not json",
        shown(amended),
        shown(amended),
        shown(amended),
        shown(amended),
    )
    waits = []
    with Ledger(tmp_path / "follow.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        polls = follower.follow(
            GAME, URL, rules=BASKETBALL_RULES, interval=10, patience=30, sleep=waits.append
        )
        assert [p.status for p in polls] == [
            "taken",
            "failed",
            "failed",
            "failed",
            "taken",
            "taken",
            "taken",
            "taken",
            "taken",
            "unreadable",
            "taken",
            "taken",
            "taken",
        ]
        assert [p.final for p in polls] == [
            False,
            None,
            None,
            None,
            False,
            True,
            True,
            True,
            True,
            None,
            True,
            True,
            True,
        ]
        # After a failure the wait doubles up to the patience given, then returns.
        assert waits == [10, 20, 30, 30, 10, 10, 10, 10, 10, 10, 10, 10]
        # It stopped at the third quiet poll in a row, with one answer never asked for.
        assert len(source.answers) == 1 and [p.changed for p in polls[-3:]] == [0, 0, 0]
        state = reduce(BASKETBALL_RULES, current(held(db, polls[-1].received)))
        assert (state.phase, state.home, state.away) == ("final", 6, 3)
        # Without a place to keep answers, only the ledger is written.
        assert not list(tmp_path.glob("**/polls.jsonl"))
        with pytest.raises(ValueError, match="this follower keeps no answers"):
            follower.kept(polls[0].sha256)
        for bad in (dict(interval=0), dict(settle=0), dict(interval=10, patience=5)):
            with pytest.raises(ValueError, match="wait a positive time"):
                follower.follow(GAME, URL, rules=BASKETBALL_RULES, **bad)
    # A game that has not ended is followed however long it shows nothing new, and a
    # play list that says it is over is not believed against the rules.
    early = shown([*PLAYS[:3], espn(22, "End Game", 1, "0:00", 701)])
    source, waits = Source(*[early] * 5, *[shown(PLAYS)] * 4), []
    with Ledger(tmp_path / "waiting.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        polls = follower.follow(GAME, URL, rules=BASKETBALL_RULES, settle=2, sleep=waits.append)
        assert [(p.final, p.changed > 0) for p in polls] == [
            (False, True),
            (False, False),
            (False, False),
            (False, False),
            (False, False),
            (True, True),
            (True, False),
            (True, False),
        ]
        assert len(source.answers) == 1 and waits == [10.0] * 7
    # A limit stops it whatever was found, with no wait after the last poll.
    source, waits = Source(shown(PLAYS[:3]), shown(PLAYS[:4]), shown(PLAYS[:5])), []
    with Ledger(tmp_path / "limited.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        polls = follower.follow(GAME, URL, rules=BASKETBALL_RULES, limit=2, sleep=waits.append)
        assert len(polls) == 2 and waits == [10.0] and len(source.answers) == 1


def test_an_answer_s_receipt_time_is_the_clock_s_when_it_has_all_arrived(monkeypatch):
    order = []

    class Answer:
        def __init__(self, body, date):
            self.body, self.headers = body, {"Date": date} if date else {}

        def read(self, most):
            order.append("read")
            return self.body[:most]

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def clock():
        order.append("clock")
        return START

    served = START - timedelta(seconds=40)
    asked = []

    def opened(body, date):
        def urlopen(url, timeout):
            asked.append((url, timeout))
            return Answer(body, date)

        return urlopen

    monkeypatch.setattr(module, "urlopen", opened(b"{}", format_datetime(served, usegmt=True)))
    answer = get(URL, clock=clock, timeout=3)
    assert (answer.body, answer.received, answer.served, answer.url) == (b"{}", START, served, URL)
    # The clock is read after the body, not before the request.
    assert order == ["read", "clock"] and asked == [(URL, 3)]
    monkeypatch.setattr(module, "urlopen", opened(b"{}", "yesterday-ish"))
    assert get(URL, clock=clock).served is None
    monkeypatch.setattr(module, "urlopen", opened(b"{}", None))
    assert get(URL, clock=clock).served is None
    monkeypatch.setattr(module, "urlopen", opened(b"x" * 11, None))
    assert get(URL, clock=clock, limit=11).body == b"x" * 11
    with pytest.raises(ValueError, match="the answer is larger than 10 bytes"):
        get(URL, clock=clock, limit=10)
    with pytest.raises(ValueError, match="a source is asked over https"):
        get("http://source.test/summary", clock=clock)
    with pytest.raises(ValueError, match="a source is asked over https"):
        get("file:///etc/hosts", clock=clock)


def test_the_source_s_addresses_and_its_list_of_games():
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
    assert espn_summary("401810123") == f"{base}summary?event=401810123"
    assert espn_scoreboard() == f"{base}scoreboard"
    assert espn_scoreboard("20261215") == f"{base}scoreboard?dates=20261215"
    for bad in ("0022500029&x=1", "abc", ""):
        with pytest.raises(ValueError, match="the source's event ID is a number"):
            espn_summary(bad)
    for bad in ("2026-12-15", "202612", "tomorrow"):
        with pytest.raises(ValueError, match="a day is written YYYYMMDD"):
            espn_scoreboard(bad)

    def listed(id, date, state, home, away, name=None):
        teams = [
            {"homeAway": "away", "team": {"abbreviation": away}},
            {"homeAway": "home", "team": {"abbreviation": home}},
        ]
        told = {"state": state} if name is None else {"state": state, "name": name}
        return {
            "id": id,
            "date": date,
            "status": {"type": told},
            "competitions": [{"competitors": teams}],
        }

    board = {
        "events": [
            listed("402", "2026-12-16T03:00Z", "pre", "LAL", "DEN"),
            listed("401", "2026-12-16T00:30Z", "in", "BOS", "NYK", "STATUS_IN_PROGRESS"),
        ]
    }
    assert espn_games(board) == [
        {
            "id": "401",
            "starts": T.replace(2026, 12, 16, 0, 30),
            "state": "in",
            "status": "STATUS_IN_PROGRESS",
            "home": "BOS",
            "away": "NYK",
        },
        {
            "id": "402",
            "starts": T.replace(2026, 12, 16, 3, 0),
            "state": "pre",
            "status": None,
            "home": "LAL",
            "away": "DEN",
        },
    ]
    assert espn_games({}) == []


def test_several_games_are_watched_in_turn_each_at_its_own_pace(tmp_path):
    other = EventKey("basketball", "nba", "2027", "g2")
    urls = {GAME: URL, other: "https://source.test/summary?event=402"}
    answers = {
        URL: [shown(PLAYS), shown(PLAYS), shown(PLAYS)],
        urls[other]: [
            shown(PLAYS[:4]),
            URLError("down"),
            URLError("down"),
            shown(PLAYS),
            shown(PLAYS),
            shown(PLAYS),
        ],
    }
    source = Source()
    asked = []

    def fetch(url):
        asked.append(url.split("=")[1])
        source.answers = [answers[url].pop(0)]
        return source.fetch(url)

    waits = []
    with Ledger(tmp_path / "night.sqlite") as db:
        follower = Follower(Intake(db, SCOPE, "espn"), translate, fetch=fetch, clock=source.clock)
        watched = follower.watch(
            urls, rules=BASKETBALL_RULES, interval=10, settle=2, patience=40, sleep=waits.append
        )
        assert [p.status for p in watched[GAME]] == ["taken", "taken", "taken"]
        assert [p.status for p in watched[other]] == [
            "taken",
            "failed",
            "failed",
            "taken",
            "taken",
            "taken",
        ]
        # The first game is left after its second quiet poll. The second waits twice as
        # long after each failure, and is asked alone from then on.
        assert asked == ["401", "402", "401", "402", "401", "402", "402", "402", "402"]
        assert waits == [10.0, 10.0, 10.0, 40.0, 10.0, 10.0]
        for key in urls:
            state = reduce(BASKETBALL_RULES, current(held(db, START + timedelta(hours=1), key)))
            assert (state.phase, state.home, state.away) == ("final", 7, 3)
        assert follower.watch({}, rules=BASKETBALL_RULES) == {}


def test_a_day_s_games_that_have_started_are_followed_from_the_command(tmp_path, capsys):
    def listed(id, state, home, away):
        teams = [
            {"homeAway": "home", "team": {"abbreviation": home}},
            {"homeAway": "away", "team": {"abbreviation": away}},
        ]
        return {
            "id": id,
            "date": "2026-12-16T00:30Z",
            "status": {"type": {"state": state}},
            "competitions": [{"competitors": teams}],
        }

    board = {"events": [listed("401", "post", "BOS", "NYK"), listed("402", "pre", "LAL", "DEN")]}
    asked = []
    source = Source()

    def fetch(url):
        asked.append(url)
        body = json.dumps(board).encode() if "scoreboard" in url else shown(PLAYS)
        source.answers = [body]
        return source.fetch(url)

    ledger, keep = tmp_path / "night.sqlite", tmp_path / "night"
    arguments = ["--ledger", str(ledger), "--keep", str(keep), "--day", "20261215"]
    assert module.main(arguments, fetch=fetch, sleep=lambda _: None) == 0
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
    # The game that has not started is left alone, and the other is followed to its end.
    # The day's list is asked for before and after, for how the day's games ended.
    day = f"{base}scoreboard?dates=20261215"
    assert asked == [day, *[f"{base}summary?event=401"] * 4, day]
    assert capsys.readouterr().out == "NYK at BOS (401): 4 taken, ended\n"
    lists = module.days(keep)
    assert [(x["day"], x["url"], x["status"]) for x in lists] == [("20261215", day, "kept")] * 2
    assert json.loads(module.kept(keep, lists[0]["sha256"])) == board
    assert lists[0]["received"] < lists[1]["asked"]
    with Ledger(ledger) as db:
        facts = list(db.view(Scope("basketball", "nba", "2027")).changes(START + timedelta(days=1)))
        assert {f.event_id for f in facts} == {"401"} and len(facts) >= len(PLAYS)
        # The command keeps the source's own scoreboard beside the actions.
        assert [f.data["home"] for f in facts if f.kind == BOARD] == [5]
    assert len((keep / "polls.jsonl").read_text().splitlines()) == 4
    # It says when it began, with which code and with what settings.
    from statseye.engine import version

    (began,) = module._lines(keep / module.STARTS)
    assert began["code"] == version.code() and began["settings"]["day"] == "20261215"
    assert began["settings"]["keep"] == str(keep) and began["at"] <= lists[0]["asked"]
    # How many unchanged answers end a game is the caller's to say.
    asked.clear()
    patient = [
        "--ledger",
        str(tmp_path / "p.sqlite"),
        "--keep",
        str(tmp_path / "p"),
        "--settle",
        "5",
    ]
    assert module.main([*patient, "--day", "20261215"], fetch=fetch, sleep=lambda _: None) == 0
    assert len(asked) == 8 and capsys.readouterr().out == "NYK at BOS (401): 6 taken, ended\n"
    # Named games are followed whatever their state, for as many rounds as asked.
    asked.clear()
    again = ["--ledger", str(tmp_path / "b.sqlite"), "--keep", str(tmp_path / "b"), "--rounds", "1"]
    assert module.main([*again, "402"], fetch=fetch, sleep=lambda _: None) == 0
    assert asked == [f"{base}scoreboard", f"{base}summary?event=402", f"{base}scoreboard"]
    assert capsys.readouterr().out == "DEN at LAL (402): 1 taken, ended\n"
    with pytest.raises(SystemExit):
        module.main([*again, "999"], fetch=fetch)
    assert "not among that day's games: 999" in capsys.readouterr().err
    board["events"] = [listed("402", "pre", "LAL", "DEN")]
    asked.clear()
    assert module.main(arguments, fetch=fetch) == 0 and len(asked) == 1
    assert capsys.readouterr().out == "no game of that day has started\n"
    # With --wait a game that has not started is followed too, first asked at its start.
    board["events"] = [listed("401", "in", "BOS", "NYK"), listed("402", "pre", "LAL", "DEN")]
    asked.clear()
    waits = []
    tip = T.replace(2026, 12, 16, 0, 30)
    waiting = ["--ledger", str(tmp_path / "c.sqlite"), "--keep", str(tmp_path / "c"), "--wait"]
    done = module.main(
        waiting, fetch=fetch, sleep=waits.append, clock=lambda: tip - timedelta(seconds=25)
    )
    assert done == 0 and waits[:3] == [10.0, 10.0, 5.0]
    assert [url[-3:] for url in asked[1:6]] == ["401", "401", "401", "402", "401"]
    out = capsys.readouterr().out
    assert out == "NYK at BOS (401): 4 taken, ended\nDEN at LAL (402): 4 taken, ended\n"
    assert [module.nba_season(day) for day in ("20261215", "20270415", "20270801")] == [
        "2027",
        "2027",
        "2028",
    ]
    with pytest.raises(ValueError, match="a day is written YYYYMMDD"):
        module.nba_season("2026")


def test_a_night_left_running_ends_however_its_games_go(tmp_path, capsys):
    def listed(id, state, home, away, name):
        teams = [
            {"homeAway": "home", "team": {"abbreviation": home}},
            {"homeAway": "away", "team": {"abbreviation": away}},
        ]
        return {
            "id": id,
            "date": "2026-12-16T00:30Z",
            "status": {"type": {"state": state, "name": name}},
            "competitions": [{"competitors": teams}],
        }

    board = {
        "day": {"date": "2026-12-15"},
        "events": [
            listed("401", "in", "BOS", "NYK", "STATUS_IN_PROGRESS"),
            listed("402", "post", "LAL", "DEN", "STATUS_POSTPONED"),
            listed("403", "pre", "MIA", "ORL", "STATUS_CANCELED"),
        ],
    }
    asked, source = [], Source()
    started = shown(PLAYS[:3])

    def fetch(url):
        asked.append(url)
        # The game under way never ends: its list stays as it was.
        source.answers = [json.dumps(board).encode() if "scoreboard" in url else started]
        return source.fetch(url)

    keep, waits = tmp_path / "night", []
    arguments = ["--ledger", str(tmp_path / "n.sqlite"), "--keep", str(keep), "--wait"]
    done = module.main([*arguments, "--hours", "0.01"], fetch=fetch, sleep=waits.append)
    base = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
    # Games put off or called off are said and left alone, and the night stops at its time.
    out = capsys.readouterr().out.splitlines()
    assert done == 0 and out[:2] == [
        "DEN at LAL (402): left, the source has it STATUS_POSTPONED",
        "ORL at MIA (403): left, the source has it STATUS_CANCELED",
    ]
    assert out[2].startswith("NYK at BOS (401): ") and out[2].endswith(", not ended")
    assert sum(waits) <= 36 and len(waits) == 3 and set(asked[1:-1]) == {f"{base}summary?event=401"}
    # It asks for the day the source said it was, not for whatever day it is by then.
    assert asked[0] == f"{base}scoreboard" and asked[-1] == f"{base}scoreboard?dates=20261215"
    assert [x["day"] for x in module.days(keep)] == [None, "20261215"]
    with pytest.raises(SystemExit):
        module.main([*arguments, "--hours", "0"], fetch=fetch)
    assert "--hours is a positive number" in capsys.readouterr().err
    with pytest.raises(ValueError, match="stop after a positive time"):
        Follower(Intake(Ledger(tmp_path / "x.sqlite"), SCOPE, "espn"), None).watch(
            {GAME: URL}, rules=BASKETBALL_RULES, most=0
        )

    # A day's list that cannot be had is a line of its own, and stops the night before it starts.
    def failing(url):
        raise URLError("no route to host")

    assert module.main([*arguments, "--day", "20261216"], fetch=failing) == 1
    assert "the day's list could not be had" in capsys.readouterr().out
    last = module.days(keep)[-1]
    assert (last["day"], last["status"], "sha256" in last) == ("20261216", "failed", False)
    assert "no route to host" in last["error"] and last["completed"] >= last["asked"]
    # A line cut short by a stopped process spoils none after it.
    with (keep / module.DAYS).open("a") as log:
        log.write('{"day": "2026')
    assert module.ask_day(keep, "20261217", fetch=fetch) is not None
    assert [x["day"] for x in module.days(keep)][-2:] == ["20261216", "20261217"]
    # A last line not yet ended is still being written, and is not read.
    with (keep / module.DAYS).open("a") as log:
        log.write(json.dumps({"day": "20261218", "status": "kept"}))
    assert [x["day"] for x in module.days(keep)][-1] == "20261217"
    assert module.days(tmp_path / "nowhere") == []


def test_the_follower_is_a_writer_of_its_own():
    # It imports no collector and nothing that opens one's files.
    tree = ast.parse(Path(module.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            imported |= {name.name for name in node.names}
    assert imported == {
        "..core",
        "..ledger",
        ".future",
        ".grammar",
        ".intake",
        ".rules",
        ".translate",
        ".version",
        "argparse",
        "collections.abc",
        "dataclasses",
        "datetime",
        "email.utils",
        "gzip",
        "hashlib",
        "http.client",
        "json",
        "pathlib",
        "time",
        "urllib.request",
    }
    # What says which code is running reads only its own files, and asks git of its folder.
    from statseye.engine import version

    tree = ast.parse(Path(version.__file__).read_text())
    named = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    named |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert named == {"functools", "hashlib", "pathlib", "subprocess"}
    assert isinstance(Polled("g1", START, "failed"), Polled) and module.STATUSES == (
        "taken",
        "repeat",
        "stale",
        "doubted",
        "unreadable",
        "failed",
    )


def test_a_follower_refuses_a_ledger_some_other_writer_has_written(tmp_path):
    with Ledger(tmp_path / "shared.sqlite") as db:
        db.append([espn_basketball(summary(PLAYS[:2]), GAME)[1].fact("espn")])
        with pytest.raises(ValueError, match="holds a batch"):
            Follower(Intake(db, SCOPE, "espn"), translate)


def test_a_play_list_that_comes_back_empty_or_cut_short_is_doubted_before_it_is_taken(tmp_path):
    empty = shown([])
    source = Source(
        shown(PLAYS[:8]),
        # The source answers with no plays at all, once.
        empty,
        shown(PLAYS[:8]),
        # One play dropped is a correction like any other.
        shown([*PLAYS[:5], *PLAYS[6:8]]),
        # Cut short to its first two plays, twice.
        shown(PLAYS[:2]),
        shown(PLAYS[:2]),
        shown(PLAYS[:9]),
        # Empty for as long as it takes to be believed.
        empty,
        URLError("down"),
        empty,
        empty,
        shown(PLAYS),
    )
    keep = tmp_path / "kept"
    with Ledger(tmp_path / "follow.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, keep=keep, clock=source.clock
        )

        def score(at):
            state = reduce(BASKETBALL_RULES, held(db, at))
            return state.home, state.away

        first = follower.poll(GAME, URL)
        mark, n = db.watermark, first.taken.inserted
        assert (first.status, score(first.received)) == ("taken", (7, 3))
        gone = follower.poll(GAME, URL)
        # Nothing is withdrawn and nothing written: the game is as it was.
        assert (gone.status, gone.taken, gone.changed) == ("doubted", None, 0)
        assert gone.error == f"Shrunk: g1: a complete snapshot lacks {n} of the {n} actions held"
        assert db.watermark == mark and score(gone.received) == (7, 3)
        # The answer is kept all the same, and the poll has its line.
        assert follower.kept(gone.sha256) == empty and gone.received is not None
        back = follower.poll(GAME, URL)
        assert (back.status, back.changed, back.taken.unchanged) == ("taken", 0, n)
        dropped = follower.poll(GAME, URL)
        assert (dropped.status, dropped.taken.withdrawn) == ("taken", 1)
        assert score(dropped.received) == (5, 3)
        short = [follower.poll(GAME, URL), follower.poll(GAME, URL)]
        assert [p.status for p in short] == ["doubted", "doubted"]
        assert score(short[-1].received) == (5, 3)
        # A whole answer after them is taken, and the count of doubts starts again.
        whole = follower.poll(GAME, URL)
        assert (whole.status, whole.taken.withdrawn, score(whole.received)) == ("taken", 0, (7, 3))
        held_now = sum(not a.withdrawn for a in current(held(db, whole.received)))
        believed = [follower.poll(GAME, URL) for _ in range(4)]
        assert [p.status for p in believed] == ["doubted", "failed", "doubted", "taken"]
        # The third answer in a row that lacks them is taken as it stands, dated when
        # it arrived. Until then the plays stood.
        assert believed[-1].taken.withdrawn == held_now
        assert score(believed[2].received) == (7, 3) and score(believed[-1].received) == (0, 0)
        again = follower.poll(GAME, URL)
        assert (again.status, score(again.received)) == ("taken", (7, 3))
        lines = polls(keep, "g1")
        doubted = [line for line in lines if line["status"] == "doubted"]
        assert len(doubted) == 5 and all("received" in d and "sha256" in d for d in doubted)
    # However few are held, a list that lacks them all is doubted.
    source = Source(shown(PLAYS[:2]), shown([]), shown(PLAYS[:2]))
    with Ledger(tmp_path / "early.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        found = [follower.poll(GAME, URL) for _ in range(3)]
        assert [p.status for p in found] == ["taken", "doubted", "taken"]
        assert (found[0].taken.inserted, found[2].taken.unchanged) == (3, 3)
    # How much may go at once is the caller's to say.
    source = Source(shown(PLAYS), shown(PLAYS[:5]), shown(PLAYS[:5]), shown(PLAYS[:5]))
    with Ledger(tmp_path / "strict.sqlite") as db:
        intake = Intake(db, SCOPE, "espn")
        trusting = Follower(intake, translate, fetch=source.fetch, clock=source.clock, share=0.9)
        assert [trusting.poll(GAME, URL).status for _ in range(2)] == ["taken", "taken"]
        wary = Follower(intake, translate, fetch=source.fetch, clock=source.clock, few=0, share=0)
        assert wary.poll(GAME, URL).status == "taken"
        source.answers = [shown(PLAYS[:4]), shown(PLAYS[:4])]
        once = Follower(intake, translate, fetch=source.fetch, clock=source.clock, confirm=1)
        assert wary.poll(GAME, URL).status == "doubted" and once.poll(GAME, URL).status == "taken"
        for bad in (dict(few=-1), dict(share=1.5), dict(confirm=0)):
            with pytest.raises(ValueError, match="few is a count"):
                Follower(intake, translate, **bad)
        # The intake's own guard: refused whole, and only when asked to judge.
        actions = translate(summary(PLAYS[:2]), GAME)
        at = START + timedelta(hours=1)
        mark = db.watermark
        with pytest.raises(Shrunk, match="lacks 3 of the 6 actions held") as refused:
            intake.take("g1", actions, received=at, allow=lambda missing, held: False)
        assert (refused.value.missing, refused.value.held, db.watermark) == (3, 6, mark)
        asked = []
        taken = intake.take(
            "g1", actions, received=at, allow=lambda *counts: asked.append(counts) or True
        )
        assert (taken.withdrawn, [(len(gone), n) for gone, n in asked]) == (3, [(3, 6)])
        # A page withdraws nothing, so there is nothing to judge.
        page = intake.take(
            "g1",
            actions[:1],
            received=at + SECOND,
            complete=False,
            allow=lambda *counts: False,
        )
        assert page.status == "taken"


def test_a_poll_that_fails_or_is_doubted_breaks_the_run_of_unchanged_answers(tmp_path):
    over = shown(PLAYS)
    source = Source(over, over, over, URLError("down"), over, over, over, over)
    with Ledger(tmp_path / "failed.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        found = follower.follow(GAME, URL, rules=BASKETBALL_RULES, sleep=lambda wait: None)
        # Two unchanged answers, a failure, and then three in a row are still needed.
        assert [p.status for p in found] == ["taken"] * 3 + ["failed"] + ["taken"] * 3
        assert [p.changed for p in found[-3:]] == [0, 0, 0] and len(source.answers) == 1
    source = Source(over, over, over, shown([]), over, over, over, over)
    with Ledger(tmp_path / "doubted.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"), translate, fetch=source.fetch, clock=source.clock
        )
        found = follower.follow(GAME, URL, rules=BASKETBALL_RULES, sleep=lambda wait: None)
        assert [p.status for p in found] == ["taken"] * 3 + ["doubted"] + ["taken"] * 3
        assert len(source.answers) == 1


def test_the_source_s_scoreboard_is_kept_beside_the_actions_and_never_mixed_with_them(tmp_path):
    def answer(plays, score, **status):
        body = summary(plays, final=score)
        body["header"]["competitions"][0]["status"] = status
        return json.dumps(body).encode()

    live = dict(period=1, displayClock="11:40", type={"state": "in"})
    source = Source(
        answer(PLAYS[:2], (2, 0), **live),
        # The scoreboard moves on before the play list does.
        answer(PLAYS[:2], (2, 3), **live),
        answer(PLAYS[:2], (2, 3), **live),
        answer(PLAYS[:4], (2, 3), period=2, displayClock="11:00", type={"state": "in"}),
        json.dumps({"header": {"competitions": [{"competitors": []}]}, "plays": []}).encode(),
    )
    with Ledger(tmp_path / "board.sqlite") as db:
        follower = Follower(
            Intake(db, SCOPE, "espn"),
            translate,
            fetch=source.fetch,
            clock=source.clock,
            board=espn_board,
        )
        found = [follower.poll(GAME, URL) for _ in range(4)]
        assert [p.status for p in found] == ["taken"] * 4
        boards = list(db.view(SCOPE).changes(found[-1].received, kind=BOARD, event_id="g1"))
        # Stored when it changes, with the receipt time of the answer that showed it.
        assert [(f.revision, f.received_at) for f in boards] == [
            (1, found[0].received),
            (2, found[1].received),
            (3, found[3].received),
        ]
        assert boards[1].data == {"home": 2, "away": 3, "period": 1, "clock": 700.0, "state": "in"}
        assert boards[2].data["period"] == 2 and all(f.source == "espn" for f in boards)
        # The second answer changed no action, and the actions never took the scoreboard's word.
        assert (found[1].changed, found[2].changed) == (0, 0)
        state = reduce(BASKETBALL_RULES, held(db, found[2].received))
        assert (state.home, state.away) == (2, 0)
        # An unchanged scoreboard is not stored again: the third answer wrote only its record.
        third = [
            f
            for f in db.view(SCOPE).changes(found[2].received)
            if f.received_at == found[2].received
        ]
        assert [f.kind for f in third] == ["intake"]
        # A header with no score has no scoreboard to keep.
        assert espn_board(summary(PLAYS[:2], final=("", ""))) is None
        bare = summary(PLAYS[:2])
        del bare["header"]["competitions"][0]["competitors"][0]["score"]
        assert espn_board(bare) is None
        assert espn_board(summary(PLAYS[:2])) == {
            "home": 5,
            "away": 3,
            "period": None,
            "clock": None,
            "state": None,
        }
        # With nothing held, an empty list is a game that has not begun.
        other = EventKey("basketball", "nba", "2027", "g2")
        assert follower.poll(other, URL).status == "taken"
        assert not list(
            db.view(SCOPE).changes(START + timedelta(hours=1), kind=BOARD, event_id="g2")
        )


def test_kept_answers_are_taken_again_with_the_times_they_arrived(tmp_path):
    amended = [dict(p) for p in PLAYS]
    amended[1] = espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=3, shot=True)
    source = Source(
        shown(PLAYS[:3]),
        URLError("down"),
        b"<html>Service Unavailable</html>",
        shown(PLAYS[:6]),
        shown([]),
        shown(PLAYS[:8]),
        shown(amended),
        shown(amended),
    )
    keep = tmp_path / "kept"

    def stored(db, kind):
        rows = db.view(SCOPE).changes(START + timedelta(hours=1), kind=kind)
        return [(f.key, f.revision, f.received_at, f.effective_at, f.data) for f in rows]

    with Ledger(tmp_path / "night.sqlite") as night, Ledger(tmp_path / "again.sqlite") as again:
        follower = Follower(
            Intake(night, SCOPE, "espn"),
            translate,
            fetch=source.fetch,
            keep=keep,
            clock=source.clock,
        )
        first = [follower.poll(GAME, URL, rules=BASKETBALL_RULES) for _ in range(8)]
        assert [p.status for p in first] == [
            "taken",
            "failed",
            "unreadable",
            "taken",
            "doubted",
            "taken",
            "taken",
            "taken",
        ]
        asked = len(source.asked)
        # A second follower, over a ledger of its own, with a reader the night did not have.
        second = Follower(
            Intake(again, SCOPE, "espn"),
            translate,
            fetch=source.fetch,
            clock=source.clock,
            board=espn_board,
        )
        taken = retake(keep, second, rules=BASKETBALL_RULES)
        # Every answer that arrived, in order. The poll that got none has nothing to take.
        answered = [p for p in first if p.status != "failed"]
        assert [(p.status, p.received, p.asked, p.sha256, p.final) for p in taken] == [
            (p.status, p.received, p.asked, p.sha256, p.final) for p in answered
        ]
        assert [p.taken for p in taken] == [
            p.taken and replace(p.taken, watermark=q.taken.watermark)
            for p, q in zip(answered, taken, strict=True)
        ]
        # The same actions, versions and receipt times, and the same record of snapshots.
        assert stored(again, "action") == stored(night, "action")
        assert stored(again, "intake") == stored(night, "intake")
        assert len(stored(again, BOARD)) == 1 and not stored(night, BOARD)
        # The source's own time comes back too, and nothing was asked or written to the log.
        notes = [batch["provenance"] for batch in again.batches()]
        assert {note["served_at"] for note in notes} == {"2026-11-01T23:55:00.000000Z"}
        assert {note["url"] for note in notes} == {URL}
        assert len(source.asked) == asked and len(polls(keep)) == 8
        assert not (tmp_path / "again").exists()
        # Taking them again changes nothing, and one event can be asked for alone.
        mark = again.watermark
        assert {p.status for p in retake(keep, second) if p.taken} == {"repeat", "stale"}
        assert again.watermark == mark
        assert retake(keep, second, events=["g2"]) == []
        assert len(polls(keep, "g1")) == 8 and polls(keep, "g2") == []
        # A line still being written is left out.
        with (keep / "polls.jsonl").open("a") as log:
            log.write('{"event": "g1", "asked": "2026-11-02T0')
        assert len(polls(keep)) == 8
        # Kept bytes that are not what they are named for stop the retaking.
        name = first[3].sha256
        assert kept(keep, name) == shown(PLAYS[:6])
        (keep / "raw" / f"{name}.gz").write_bytes(gzip.compress(b"other"))
        with Ledger(tmp_path / "third.sqlite") as third:
            fresh = Follower(Intake(third, SCOPE, "espn"), translate)
            with pytest.raises(ValueError, match="is not the bytes it is named for"):
                retake(keep, fresh)
            # What came before the bad answer was taken, and nothing after it.
            assert len(stored(third, "intake")) == 1
        with pytest.raises(ValueError, match="named by its SHA-256"):
            kept(keep, "../polls")
