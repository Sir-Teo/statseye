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
)
from statseye.engine.grammar import Action, current, reduce
from statseye.engine.intake import Intake
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.translate import espn_basketball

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
        assert late.taken.inserted == 3 and late.received == START + 11 * SECOND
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

    def listed(id, date, state, home, away):
        teams = [
            {"homeAway": "away", "team": {"abbreviation": away}},
            {"homeAway": "home", "team": {"abbreviation": home}},
        ]
        return {
            "id": id,
            "date": date,
            "status": {"type": {"state": state}},
            "competitions": [{"competitors": teams}],
        }

    board = {
        "events": [
            listed("402", "2026-12-16T03:00Z", "pre", "LAL", "DEN"),
            listed("401", "2026-12-16T00:30Z", "in", "BOS", "NYK"),
        ]
    }
    assert espn_games(board) == [
        {
            "id": "401",
            "starts": T.replace(2026, 12, 16, 0, 30),
            "state": "in",
            "home": "BOS",
            "away": "NYK",
        },
        {
            "id": "402",
            "starts": T.replace(2026, 12, 16, 3, 0),
            "state": "pre",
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
    assert asked == [f"{base}scoreboard?dates=20261215", *[f"{base}summary?event=401"] * 4]
    assert capsys.readouterr().out == "NYK at BOS (401): 4 taken, ended\n"
    with Ledger(ledger) as db:
        facts = list(db.view(Scope("basketball", "nba", "2027")).changes(START + timedelta(days=1)))
        assert {f.event_id for f in facts} == {"401"} and len(facts) >= len(PLAYS)
    assert len((keep / "polls.jsonl").read_text().splitlines()) == 4
    # Named games are followed whatever their state, for as many rounds as asked.
    asked.clear()
    again = ["--ledger", str(tmp_path / "b.sqlite"), "--keep", str(tmp_path / "b"), "--rounds", "1"]
    assert module.main([*again, "402"], fetch=fetch, sleep=lambda _: None) == 0
    assert asked == [f"{base}scoreboard", f"{base}summary?event=402"]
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
    assert isinstance(Polled("g1", START, "failed"), Polled) and module.STATUSES == (
        "taken",
        "repeat",
        "stale",
        "unreadable",
        "failed",
    )


def test_a_follower_refuses_a_ledger_some_other_writer_has_written(tmp_path):
    with Ledger(tmp_path / "shared.sqlite") as db:
        db.append([espn_basketball(summary(PLAYS[:2]), GAME)[1].fact("espn")])
        with pytest.raises(ValueError, match="holds a batch"):
            Follower(Intake(db, SCOPE, "espn"), translate)
