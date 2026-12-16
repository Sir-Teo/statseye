"""What was known when: receipts judged at the showing, polls by their arrival, and each
missing play confirmed on its own.

Nothing here touches a network. The two real games are read from the answers a follower
kept, up to a time that had passed when the pins were made.
"""

import hashlib
import json
import os
from urllib.error import URLError

import pytest

pytest.importorskip("numpy")
from test_engine_follow import URL
from test_engine_health import CLEVELAND, SCOPE, Feed, _t, at, plays, stored, translate
from test_engine_state import tables

from statseye import Ledger
from statseye.core import Fact, Scope, canonical
from statseye.engine import BASKETBALL, Engine, EventKey, FinishLive, total
from statseye.engine.follow import Follower, Response, kept, polls, retake
from statseye.engine.grammar import sighting
from statseye.engine.health import feed_health
from statseye.engine.intake import CURSOR, Intake
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.timing import TIMING, Timing, policy
from statseye.engine.translate import espn_board
from statseye.finish import Finish


def engine(view, size=None, **more):
    made = tables()
    if size is not None:
        made = FinishLive(BASKETBALL, {m: Finish(*size, reflect=False) for m in ("halftime",)})
    found = Engine()
    found.register(
        "nba", BASKETBALL, [made], view=view, source="espn", rules=BASKETBALL_RULES, **more
    )
    return found


def answers(source, event, seconds):
    """A snapshot record for each second, as an intake leaves them, and nothing else."""
    for n, second in enumerate(seconds, 1):
        yield Fact(
            scope=SCOPE,
            event_id=event,
            source=source,
            kind=CURSOR,
            revision=n,
            received_at=at(second),
            value={"digest": str(n)},
        )


def test_a_first_snapshot_record_after_a_showing_changes_nothing_about_it(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.follow("a1", 0)
        feed.follow("c1", 9000)
        actions, receipts = stored(db, "c1")
    bare = sighting(BASKETBALL_RULES, actions, "halftime")
    shown = bare.moment.at
    later = [r for r in receipts if r > shown]
    assert bare.quality == "observed" and later
    # Records that begin after the showing, 70 seconds on or at any time, say nothing of it.
    for found in ([at(10505 + 70)], later, []):
        assert sighting(BASKETBALL_RULES, actions, "halftime", receipts=found) == bare
    # A record at or before the showing does, and only so far as the showing.
    before = [r for r in receipts if r <= shown]
    told = sighting(BASKETBALL_RULES, actions, "halftime", receipts=before)
    assert told.before == at(10490) and told.waited == 15.0
    assert sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts) == told
    # An action that arrived earlier was received, though no record was kept of that answer.
    only = sighting(BASKETBALL_RULES, actions, "halftime", receipts=[shown])
    assert (only.quality, only.before) == ("delayed", bare.before) and only.waited > 120

    # The whole engine over actions alone, before and after a first record 70 seconds late.
    with Ledger(tmp_path / "bare.sqlite") as db:
        for event, shift in (("a1", 0), ("c1", 9000)):
            for n, play in enumerate(translate(_summary(plays(shift)), EventKey.of(SCOPE, event))):
                # Each play received five seconds after its stamp, on no snapshot's record.
                db.append([_received(play, n, 5).fact("espn")])
        early = engine(db.view(SCOPE))
        db.append(answers("espn", "c1", [10505 + 70, 11000]))
        late = engine(db.view(SCOPE))
        for ask in (
            lambda e: e.event("nba", "c1").sighting("halftime"),
            lambda e: e.coverage("nba", until=at(11000)).to_dict(),
            lambda e: e.events("nba", "halftime", faithful=True),
            lambda e: e.event("nba", "c1").forecast("halftime").forecast_id,
            lambda e: [f.forecast_id for f in e.replay("nba", as_of="halftime", faithful=True)],
            lambda e: e.score("nba", [total], as_of="halftime", faithful=True).outcomes,
        ):
            assert ask(early) == ask(late)
        assert early.events("nba", "halftime", faithful=True) == [EventKey.of(SCOPE, "c1")]
    assert len(rows) == 10


def _summary(rows):
    from test_engine_grammar import summary

    return summary(rows)


def _received(action, n, delay):
    from dataclasses import replace
    from datetime import timedelta

    return replace(
        action, available_at=action.effective_at + timedelta(seconds=delay), basis="recorded"
    )


def test_of_an_answer_in_flight_only_the_asking_is_known(tmp_path):
    rows, event = plays(), EventKey.of(SCOPE, "h1")
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.show("h1", 5, rows[:1])
        feed.show("h1", 705, rows[:3])
        actions, receipts = stored(db, "h1")

    def line(status, asked, **more):
        from statseye.core import stamp

        more = {k: stamp(at(v)) if k in ("received", "completed") else v for k, v in more.items()}
        return {"event": "h1", "status": status, "asked": stamp(at(asked)), **more}

    log = [
        line("taken", 4, received=5, sha256="a"),
        line("failed", 100, completed=108),
        line("failed", 200),
        line("taken", 704, received=705, sha256="b"),
        line("unreadable", 800, received=812, sha256="c"),
    ]
    read = []

    def report(second, log=log):
        read.clear()
        return feed_health(
            BASKETBALL_RULES,
            actions,
            snapshots=receipts,
            polls=log,
            read=lambda p: read.append(p["sha256"]) or translate(_summary(rows[:1]), event),
            until=None if second is None else at(second),
        )

    # Asked at 704 and arrived at 705: between the two nothing is known but the asking.
    mid = report(704.5)
    assert mid.polls == {
        "asked": 4,
        "known": 2,
        "in_flight": 1,
        "untimed": 1,
        "by_status": {"taken": 1, "failed": 1},
        "failed": 0.5,
        "first": at(4),
        "last": at(704),
    }
    assert (read, mid.reconstruction["answers"], mid.gaps) == (["a"], 1, None)
    assert "4 asked (1 taken, 1 failed, 1 in flight, 1 untimed), 50.0% failed" in str(mid)
    # A poll still failing is in flight too, until the time it gave up.
    assert report(104).polls["in_flight"] == 1 and not report(104).polls["failed"]
    assert report(108).polls["by_status"] == {"taken": 1, "failed": 1}
    # An answer that could not be read is unknown until it arrived, like any other.
    assert report(811).polls["in_flight"] == 1
    assert report(812).polls["by_status"]["unreadable"] == 1
    # With no bound the log is read as it is. A failure nobody timed is still a failure.
    whole = report(None)
    assert whole.polls["by_status"] == {"taken": 2, "failed": 2, "unreadable": 1}
    assert (whole.polls["in_flight"], whole.polls["untimed"]) == (0, 0)
    # What arrived later, whatever it says, leaves the earlier report as it was.
    changed = [*log[:3], line("doubted", 704, received=705, sha256="z"), *log[4:]]
    assert report(704.5, changed) == report(704.5)
    assert report(705, changed) != report(705)


def test_a_failed_poll_is_dated_when_it_was_given_up(tmp_path):
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db, tmp_path / "kept")
        failed = feed.show("h1", 30, URLError("down"))
        assert failed.completed == at(30) and failed.received is None
        assert failed.to_dict()["completed"] == polls(tmp_path / "kept")[0]["completed"]
        taken = feed.show("h1", 40, plays()[:2])
        assert taken.completed is None and "completed" not in taken.to_dict()


def test_waiting_for_the_start_is_no_gap_in_collection(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        # Answers with no play in them, an hour apart, and then the game.
        feed.show("w1", -7200, [])
        feed.show("w1", -3600, [])
        feed.show("w1", -20, [])
        feed.show("w1", 5, rows[:1])
        feed.show("w1", 25, rows[:2])
        feed.show("w1", 425, rows[:2])
        report = engine(db.view(SCOPE)).feed_health("nba", "w1", until=at(500))
    assert (report.waiting["n"], report.waiting["max"]) == (2, 3600.0)
    assert (report.gaps["n"], report.gaps["max"]) == (3, 400.0)
    assert report.gaps["longest_from"] == at(25)
    assert "waiting for the start: median 3590.0" in str(report)


def test_every_judgment_of_time_goes_by_the_one_policy_registered(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.follow("a1", 0)
        # The half ends 200 seconds before the source shows it.
        feed.follow("e1", 13000, slow={5: 200})
        view = db.view(SCOPE)
        strict, lenient = engine(view), engine(view, timing=Timing(300))
        game = lambda e: e.event("nba", "e1")  # noqa: E731
        for found, quality in ((strict, "delayed"), (lenient, "observed")):
            good = quality == "observed"
            assert game(found).sighting("halftime").quality == quality
            assert found.coverage("nba").timing["halftime"][quality] >= 1
            warned = game(found).forecast("halftime").provenance.warnings
            assert any(w.startswith("delayed") for w in warned) != good
            listed = [e.event_id for e in found.events("nba", "halftime", faithful=True)]
            assert listed == (["e1"] if good else [])
            replayed = list(found.replay("nba", as_of="halftime", faithful=True))
            assert len(replayed) == good
            card = found.score("nba", [total], as_of="halftime", faithful=True)
            assert sum(card.outcomes.values()) == good
            health = found.feed_health("nba", "e1", moments=["halftime"])
            assert (health.faithful == ("halftime",)) == good
            assert health.late == found.capabilities("nba")["competitions"]["nba"]["timing"]["late"]
        # One question may ask for another allowance. The policy stays as registered.
        assert game(strict).sighting("halftime", late=300).quality == "observed"
        assert game(strict).sighting("halftime").quality == "delayed"
        with pytest.raises(ValueError, match="timing is a Timing"):
            engine(view, timing=300)
    assert (TIMING.late, policy(TIMING, None), policy(TIMING, 5).late) == (120.0, TIMING, 5)
    for bad in (0, -1, float("nan"), float("inf"), True, "120"):
        with pytest.raises(ValueError, match="positive number of seconds"):
            Timing(bad)
    assert not Timing(10).slow(10, 10) and Timing(10).slow(11, None) and Timing(10).slow(None, 11)
    assert len(rows) == 10


def live(db, event="g1"):
    return Intake(db, SCOPE, "espn").held(event)[0]


def test_three_lists_cut_short_in_different_places_never_withdraw_what_one_showed(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.show("g1", 3000, rows)
        whole, mark = live(db), db.watermark
        for n, part in enumerate((rows[:2], rows[2:4], rows[4:6], rows[6:8], rows[:2]), 1):
            polled = feed.show("g1", 3000 + 10 * n, part)
            assert polled.status == "doubted"
        # Nothing was withdrawn, and the answer says which plays it could not confirm.
        assert live(db) == whole and db.watermark == mark
        assert "have been missing from 3 answers running" in polled.error
        assert "so none is withdrawn yet" in polled.error
        # The same list for three answers running is believed. Its plays had been counted
        # from when each was last shown.
        assert feed.show("g1", 3060, rows[:2]).status == "doubted"
        believed = feed.show("g1", 3070, rows[:2])
        assert believed.status == "taken"
        shown = {a.key for a in translate(_summary(rows[:2]), EventKey.of(SCOPE, "g1"))}
        assert live(db) == shown and believed.taken.withdrawn == len(whole - shown)


def test_a_play_that_shows_again_is_counted_from_nothing(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.show("g1", 3000, rows)
        whole = live(db)
        assert feed.show("g1", 3010, []).status == "doubted"
        # One play is back, among the rest still missing.
        assert feed.show("g1", 3020, rows[:1]).status == "doubted"
        # So this third answer running without the rest is only the first without it.
        assert feed.show("g1", 3030, []).status == "doubted"
        assert feed.show("g1", 3040, []).status == "doubted" and live(db) == whole
        assert feed.show("g1", 3050, []).status == "taken" and not live(db)


def test_a_repeated_or_older_answer_confirms_nothing(tmp_path):
    rows, event = plays(), EventKey.of(SCOPE, "g1")
    empty = json.dumps(_summary([])).encode()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db)
        feed.show("g1", 3000, rows)

        def offer(second):
            return feed.follower.take(event, Response(empty, at(second), URL)).status

        assert [offer(3010), offer(3010), offer(3010), offer(3005)] == ["doubted"] * 4
        # One older than the last taken is passed over by the intake, and counts for nothing.
        assert offer(2990) == "stale"
        # A failure is no answer, so it neither confirms nor clears.
        assert feed.show("g1", 3015, URLError("down")).status == "failed"
        assert feed.show("g1", 3016, b"<html>").status == "unreadable"
        assert [offer(3020), offer(3030)] == ["doubted", "taken"]
        # A repeat of the answer just taken leaves the next doubt to start from nothing.
        assert offer(3030) == "repeat"


def test_a_follower_that_starts_again_decides_as_if_it_had_not_stopped(tmp_path):
    rows, keep = plays(), tmp_path / "kept"
    short = rows[:2]

    def night(db, keep, restarts):
        feed, said = Feed(db, keep), []
        steps = [rows, short, [], rows, short, short, short, rows[:9], [], [], []]
        for n, part in enumerate(steps):
            if n in restarts:
                feed = Feed(db, keep)
            said.append(feed.show("g1", 3000 + 10 * n, part).status)
        return said, live(db)

    with Ledger(tmp_path / "whole.sqlite") as db:
        whole = night(db, keep, ())
    assert whole[0][4:7] == ["doubted", "doubted", "taken"] and whole[0][-3:] == [
        "doubted",
        "doubted",
        "taken",
    ]
    for restarts in ((2,), (5,), (6,), (5, 6), (9, 10), tuple(range(11))):
        with Ledger(tmp_path / f"{restarts}.sqlite") as db:
            assert night(db, tmp_path / f"kept{restarts}", restarts) == whole
    # Taken again from what was kept, the night is the same.
    with Ledger(tmp_path / "again.sqlite") as db:
        other = Follower(Intake(db, SCOPE, "espn"), translate)
        assert [p.status for p in retake(keep, other)] == whole[0] and live(db) == whole[1]
    # A process that kept nothing has nothing to count again, so it waits longer, not less.
    with Ledger(tmp_path / "forgetful.sqlite") as db:
        said, _ = night(db, None, (6,))
        assert said[4:7] == ["doubted", "doubted", "doubted"]

    # Stopped after the bytes were kept and before the line was written: no line, no doubt.
    with Ledger(tmp_path / "cut.sqlite") as db:
        feed = Feed(db, tmp_path / "cut")
        feed.show("g1", 3000, rows)
        feed.show("g1", 3010, [])
        feed.show("g1", 3020, [])
        log = tmp_path / "cut" / "polls.jsonl"
        log.write_text(log.read_text()[:-40])
        feed = Feed(db, tmp_path / "cut")
        assert feed.show("g1", 3030, []).status == "doubted"
        # The unfinished line stays where it is and spoils none of those around it.
        statuses = [p["status"] for p in polls(tmp_path / "cut")]
        assert statuses == ["taken", "doubted", "doubted"]
        assert len(log.read_text().splitlines()) == 4
        # A kept answer that cannot be read back is no evidence for dropping anything.
        for raw in (tmp_path / "cut" / "raw").iterdir():
            raw.write_bytes(b"spoiled")
        assert Feed(db, tmp_path / "cut").show("g1", 3040, []).status == "doubted"
        assert len(live(db)) > 10


FOLLOWED = os.environ.get("STATSEYE_FOLLOWED")
PORTLAND = "4b82f44c3c1bede38b278aaafc236c8255e00d5e5a20c4ddd6f7dd6f031ef44d"
"""The SHA-256 of the poll log's lines for 401910116 received before 05:14:50Z."""
real = pytest.mark.skipif(not FOLLOWED, reason="set STATSEYE_FOLLOWED to a follower's folder")


def _lines(event, end, pin, count):
    found = [p for p in polls(FOLLOWED, event) if p.get("received", p["asked"]) < end]
    said = hashlib.sha256("\n".join(canonical(p) for p in found).encode()).hexdigest()
    assert (len(found), said) == (count, pin)
    return found


def _rebuild(db, scope, lines):
    follower = Follower(Intake(db, scope, "espn"), translate, board=espn_board)
    for line in lines:
        response = Response(kept(FOLLOWED, line["sha256"]), _t(line["received"]), line["url"])
        follower.take(EventKey.of(scope, line["event"]), response, asked=_t(line["asked"]))


@real
def test_the_cleveland_report_at_a_cutoff_holds_only_the_answers_that_had_arrived(tmp_path):
    scope = Scope("basketball", "nba", "2027")
    lines = _lines("401910115", "2026-12-16T03:51:46Z", CLEVELAND, 210)
    with Ledger(tmp_path / "rebuilt.sqlite") as db:
        _rebuild(db, scope, lines)
        found = engine(db.view(scope))
        ask = dict(keep=FOLLOWED, translate=translate)
        cut = found.feed_health("nba", "401910115", until="2026-12-16T02:44:21.604025Z", **ask)
        assert (cut.polls["asked"], cut.polls["known"], cut.polls["in_flight"]) == (10, 9, 1)
        assert cut.reconstruction["answers"] == 9 and cut.collection["snapshots"] == 9
        then = found.feed_health("nba", "401910115", until="2026-12-16T02:44:21.670508Z", **ask)
        assert (then.polls["known"], then.polls["in_flight"]) == (10, 0)
        assert then.reconstruction["answers"] == 10


@real
def test_a_turnover_shown_after_the_half_leaves_the_half_time_forecast_alone(tmp_path):
    """Denver at Portland, 15 December 2026, to 05:14:50Z. Followed from before its first play."""
    scope = Scope("basketball", "nba", "2027")
    cleveland = _lines("401910115", "2026-12-16T03:51:46Z", CLEVELAND, 210)
    portland = _lines("401910116", "2026-12-16T05:14:50Z", PORTLAND, 222)
    half, after = "2026-12-16T05:11:23.881005Z", "2026-12-16T05:12:44.582071Z"

    def turnovers(game, when):
        return [
            sum(a.kind == "turnover" and a.side == side for a in game.actions(when))
            for side in ("home", "away")
        ]

    told = []
    for name, end in (("half", "2026-12-16T05:11:30Z"), ("later", "2026-12-16T05:14:50Z")):
        with Ledger(tmp_path / f"{name}.sqlite") as db:
            _rebuild(db, scope, cleveland)
            _rebuild(db, scope, [p for p in portland if p["received"] < end])
            # Room for a real half's scoring. Cleveland's, just over, is all it has learned.
            found = engine(db.view(scope), size=(120, 60))
            game = found.event("nba", "401910116")
            assert found.learned("nba") == {"games": 1, "skipped": {}}
            seen = game.sighting("halftime")
            future = game.forecast("halftime")
            told.append(
                (seen, turnovers(game, half), future.forecast_id, game.state(half).to_dict())
            )
            assert (seen.quality, seen.moment.at) == ("observed", _t(half))
            assert (seen.moment.state.home, seen.moment.state.away) == (45, 56)
            if name == "later":
                # The play stood in the second quarter and was first shown 81 seconds later.
                late = next(a for a in game.actions() if a.key == "401910116320")
                assert (late.kind, late.side, late.period) == ("turnover", "home", 2)
                assert late.available_at == _t(after)
                assert turnovers(game, half) == [8, 8] and turnovers(game, after) == [9, 8]
                report = found.feed_health(
                    "nba",
                    "401910116",
                    keep=FOLLOWED,
                    translate=translate,
                    until="2026-12-16T05:14:50Z",
                )
                # It was asked long before it began. That wait is told apart from the gaps.
                assert report.waiting["max"] > 4700 and report.gaps["max"] < 23
                assert report.polls["by_status"] == {"unreadable": 39, "taken": 183}
                assert report.faithful == ("halftime",)
    assert told[0] == told[1]
