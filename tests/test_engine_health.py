"""What a followed game's times are worth: how each moment came to be shown, and a report
on the collection.

Nothing here touches a network. The source is a script and the clock is one the test sets.
"""

import gzip
import hashlib
import json
import os
from datetime import datetime, timedelta
from urllib.error import URLError

import pytest

pytest.importorskip("numpy")
from test_engine_follow import GAME, PLAYS, SCOPE, URL, translate
from test_engine_grammar import SECOND, T, espn, summary
from test_engine_state import tables

from statseye import Ledger
from statseye.core import Fact, Scope, canonical
from statseye.engine import BASKETBALL, Engine, EventKey, Unsupported, total
from statseye.engine.api import FOREVER
from statseye.engine.follow import Follower, Response, polls, retake
from statseye.engine.grammar import QUALITIES, Action, Sighting, first, sighting
from statseye.engine.health import changes, feed_health, spread
from statseye.engine.intake import Intake
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.translate import espn_basketball, espn_board

SPEC = [
    (4, "Jumpball", 1, "12:00", 0, dict(team="18")),
    (9, "Jump Shot", 1, "11:40", 20, dict(team="18", value=2, shot=True)),
    (15, "End Period", 1, "0:00", 700, {}),
    (16, "Jump Shot", 2, "11:00", 800, dict(team="5", value=3, shot=True)),
    (17, "End Period", 2, "0:00", 1500, {}),
    (18, "Jump Shot", 3, "10:00", 1600, dict(team="18", value=2, shot=True)),
    (19, "End Period", 3, "0:00", 2200, {}),
    (20, "Jump Shot", 4, "9:00", 2300, dict(team="18", value=3, shot=True)),
    (21, "End Period", 4, "0:00", 2900, {}),
    (22, "End Game", 4, "0:00", 2901, {}),
]
"""The follower tests' game, 7-3 to the home side, with the second each play is stamped."""


def plays(shift=0):
    return [
        espn(n, kind, period, clock, s + shift, **more) for n, kind, period, clock, s, more in SPEC
    ]


def tally(rows):
    def side(team):
        return sum(r["scoreValue"] for r in rows if r.get("team", {}).get("id") == team)

    return side("18"), side("5")


def at(second):
    return T + second * SECOND


class Feed:
    """A follower over a scripted source, whose clock the test sets."""

    def __init__(self, db, keep=None):
        self.now, self.answer = T, None
        self.follower = Follower(
            Intake(db, SCOPE, "espn"),
            translate,
            fetch=self.fetch,
            keep=keep,
            clock=lambda: self.now,
            board=espn_board,
        )

    def fetch(self, url):
        if isinstance(self.answer, Exception):
            raise self.answer
        return Response(self.answer, self.now, url)

    def show(self, event, second, rows, score=None):
        """One poll at a second: the play list the source shows then, or its failure."""
        self.now, self.answer = at(second), rows
        if not isinstance(rows, (Exception, bytes)):
            board = tally(rows) if score is None else score
            self.answer = json.dumps(summary(rows, final=board)).encode()
        return self.follower.poll(EventKey.of(SCOPE, event), URL, rules=BASKETBALL_RULES)

    def follow(self, event, shift, *, start=1, slow=None, blind=(), until=None):
        """Poll ten seconds before each play is stamped and five after, from one play on.

        ``slow`` gives other seconds for a play to take, and the plays in
        ``blind`` are not preceded by a poll.
        """
        rows, last = plays(shift), None
        for k in range(start, len(rows) + 1):
            stamped = SPEC[k - 1][4] + shift
            quiet = stamped - 10
            seen = stamped + (slow or {}).get(k, 5)
            seen = seen if last is None else max(seen, last + 1)
            if until is not None and seen > until:
                return
            if last is not None and quiet > last and k not in blind:
                self.show(event, quiet, rows[: k - 1])
            self.show(event, seen, rows[:k])
            last = seen


def stored(db, event="g1"):
    """Every version of an event's actions from the feed, and when each snapshot was received."""

    def facts(kind):
        found = db.view(SCOPE).changes(FOREVER, kind=kind, event_id=event)
        return [f for f in found if f.source == "espn"]

    return [Action.of(f) for f in facts("action")], [f.received_at for f in facts("intake")]


def taken(tmp_path, name, *shows):
    """Every version of g1's actions after some snapshots, and when each was received."""
    with Ledger(tmp_path / f"{name}.sqlite") as db:
        intake = Intake(db, SCOPE, "espn")
        for second, rows in shows:
            intake.take("g1", translate(summary(rows), GAME), received=at(second))
        return stored(db)


def test_how_a_moment_came_to_be_shown_says_what_its_time_is_worth(tmp_path):
    rows = plays()
    assert [p["wallclock"] for p in rows] == [p["wallclock"] for p in PLAYS]
    # An answer ten seconds before the half ended, and one five seconds after.
    actions, receipts = taken(tmp_path, "seen", (805, rows[:4]), (1490, rows[:4]), (1505, rows[:5]))
    seen = sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts)
    assert (
        seen.quality == "observed"
        and seen.moment == first(BASKETBALL_RULES, actions, "halftime")[0]
    )
    assert (seen.moment.at, seen.moment.state.home, seen.moment.state.away) == (at(1505), 2, 3)
    assert (seen.before, seen.waited, seen.lag) == (at(1490), 15.0, 5.0)
    # Bounded before the showing there is nothing to judge, and nor before it is reached.
    assert (
        sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts, until=at(1504)) is None
    )
    assert sighting(BASKETBALL_RULES, actions, "end 3Q", receipts=receipts) is None
    # Without the receipts, the last arrival of an action stands in. A quiet stretch of
    # play is then not taken for a gap in collection.
    bare = sighting(BASKETBALL_RULES, actions, "halftime")
    assert (bare.quality, bare.before, bare.waited, bare.lag) == ("observed", at(805), 700.0, 5.0)

    # Nothing was received for eleven minutes before it: the collection was not watching.
    actions, receipts = taken(tmp_path, "gap", (805, rows[:4]), (1505, rows[:5]))
    gap = sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts)
    assert (gap.quality, gap.waited, gap.lag) == ("delayed", 700.0, 5.0)
    assert sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts, late=700).quality == (
        "observed"
    )
    # Watching, and the source showed it 200 seconds after its own time for it.
    # The same answer showed a basket of the third quarter, stamped 100 seconds later: the
    # delay is the delay of the play that ended the half.
    actions, receipts = taken(tmp_path, "slow", (805, rows[:4]), (1690, rows[:4]), (1700, rows[:6]))
    slow = sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts)
    assert (slow.quality, slow.waited, slow.lag) == ("delayed", 10.0, 200.0)
    assert sighting(BASKETBALL_RULES, actions, "halftime").quality == "delayed"
    # Exactly the time allowed is in time.
    kwargs = dict(receipts=receipts)
    assert sighting(BASKETBALL_RULES, actions, "halftime", late=200, **kwargs).quality == "observed"
    assert (
        sighting(BASKETBALL_RULES, actions, "halftime", late=199.9, **kwargs).quality == "delayed"
    )

    # The first answer already shows the third quarter.
    actions, receipts = taken(
        tmp_path, "late", (1650, rows[:6]), (2190, rows[:6]), (2205, rows[:7])
    )
    behind = sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts)
    assert behind == Sighting("backlog", first(BASKETBALL_RULES, actions, "halftime")[0])
    assert behind.moment.at == at(1650) and sighting(BASKETBALL_RULES, actions, "end 1Q") == (
        Sighting("backlog", first(BASKETBALL_RULES, actions, "end 1Q")[0])
    )
    # What came after collection began was crossed while it was followed.
    assert sighting(BASKETBALL_RULES, actions, "end 3Q", receipts=receipts).quality == "observed"
    # A later correction to the first half moves neither the showing nor what it is worth.
    fixed = [dict(p) for p in rows[:7]]
    fixed[1] = espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=3, shot=True)
    more, later = taken(tmp_path, "fixed", (1650, rows[:6]), (2205, rows[:7]), (2300, fixed))
    assert sighting(BASKETBALL_RULES, more, "halftime", receipts=later) == behind

    # The whole game in one answer: every moment comes with the result.
    actions, receipts = taken(tmp_path, "after", (3000, rows))
    assert sighting(BASKETBALL_RULES, actions, "halftime", receipts=receipts).quality == "hindsight"
    # So does one whose times are a single estimate for the whole game.
    at_once = espn_basketball(summary(rows), GAME, available=at(3000))
    assert sighting(BASKETBALL_RULES, at_once, "halftime").quality == "hindsight"
    # Times that are a translator's estimates are not receipts, whatever they say.
    estimated = espn_basketball(summary(rows[:6]), GAME)
    guessed = sighting(BASKETBALL_RULES, estimated, "halftime")
    assert (guessed.quality, guessed.moment.basis, guessed.before) == (
        "unavailable",
        "estimated",
        None,
    )
    # Actions the rules do not allow show nothing, so there is no moment to date.
    broken = [a for a in estimated if a.key != "period_start-1" and a.kind != "period_start"]
    assert sighting(BASKETBALL_RULES, broken, "halftime") == Sighting("unavailable")
    with pytest.raises(ValueError, match="late is a positive number of seconds"):
        sighting(BASKETBALL_RULES, actions, "halftime", late=0)
    assert QUALITIES == ("observed", "backlog", "delayed", "hindsight", "unavailable")


@pytest.fixture(scope="module")
def night(tmp_path_factory):
    """Five followed games: one whole, one joined in the third quarter, one whole, one whose
    half-time the source showed late, and one with nothing asked before the half ended."""
    folder = tmp_path_factory.mktemp("night")
    keep = folder / "kept"
    with Ledger(folder / "follow.sqlite") as db:
        feed = Feed(db, keep)
        feed.follow("a1", 0)
        feed.follow("b1", 5000, start=6)
        feed.follow("c1", 9000)
        feed.follow("e1", 13000, slow={5: 200})
        feed.follow("g9", 17000, blind={5})
        engine = Engine()
        engine.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=db.view(SCOPE),
            source="espn",
            rules=BASKETBALL_RULES,
        )
        engine.register("plain", BASKETBALL, [tables()], view=db.view(SCOPE), source="espn")
        yield engine, keep, folder


def test_a_forecast_from_a_backlog_says_so_and_is_left_out_of_a_faithful_score(night):
    engine, _, _ = night
    ids = lambda events: [e.event_id for e in events]  # noqa: E731
    # The first game had no table to forecast from. The other four have a decision.
    assert ids(engine.events("nba", "halftime")) == ["b1", "c1", "e1", "g9"]
    # Only one of them was shown the half ending while it was being followed, and in time.
    assert ids(engine.events("nba", "halftime", faithful=True)) == ["c1"]
    assert ids(engine.events("nba", "end 3Q", faithful=True)) == ["b1", "c1", "e1", "g9"]
    seen = {e: engine.event("nba", e).sighting("halftime") for e in ("a1", "b1", "c1", "e1", "g9")}
    assert {e: s.quality for e, s in seen.items()} == {
        "a1": "observed",
        "b1": "backlog",
        "c1": "observed",
        "e1": "delayed",
        "g9": "delayed",
    }
    assert (seen["c1"].before, seen["c1"].waited, seen["c1"].lag) == (at(10490), 15.0, 5.0)
    assert (seen["e1"].lag, seen["g9"].lag, seen["g9"].waited) == (200.0, 5.0, 700.0)
    # The backlog's decision is dated when collection began, in the third quarter.
    assert seen["b1"].moment.at == at(6605) and seen["b1"].before is None
    game = engine.event("nba", "b1")
    assert game.state(at(6605)).period == 3
    assert game.sighting("halftime", at=at(6604)) is None
    assert game.sighting("end 3Q").quality == "observed"
    assert engine.event("nba", "g9").sighting("halftime", late=700).quality == "observed"

    def stale(future):
        return [
            w.split(":")[0] for w in future.provenance.warnings if w.startswith(tuple(QUALITIES))
        ]

    futures = {e: engine.event("nba", e).forecast("halftime") for e in ("b1", "c1", "e1", "g9")}
    assert {e: stale(f) for e, f in futures.items()} == {
        "b1": ["backlog"],
        "c1": [],
        "e1": ["delayed"],
        "g9": ["delayed"],
    }
    said = next(w for w in futures["b1"].provenance.warnings if w.startswith("backlog"))
    assert said == (
        "backlog: halftime had already passed when the first answer for this event arrived, "
        "so the forecast is dated when collection began and not when halftime was reached"
    )
    # The score it rests on is right, and it is still there to be read.
    assert futures["b1"].provenance.as_of == at(6605)
    assert not stale(game.forecast("end 3Q"))
    # A replay says the same of each, and a faithful one leaves them out.
    replayed = {f.provenance.event_id: f for f in engine.replay("nba", as_of="halftime")}
    assert {e: f.forecast_id for e, f in replayed.items()} == {
        e: f.forecast_id for e, f in futures.items()
    }
    faithful = list(engine.replay("nba", as_of="halftime", faithful=True))
    assert [f.forecast_id for f in faithful] == [futures["c1"].forecast_id]
    every = engine.score("nba", [total], as_of="halftime")
    timely = engine.score("nba", [total], as_of="halftime", faithful=True)
    assert (every.outcomes, timely.outcomes) == ({"released": 4}, {"released": 1})
    # Bounded before the faithful one's half ended, there is none.
    assert engine.events("nba", "halftime", until=at(10504), faithful=True) == []

    cover = engine.coverage("nba")
    assert cover.moments["halftime"] == {
        "reached": 5,
        "hindsight": 0,
        "forecast": 4,
        "graded": 4,
        "pending": 0,
    }
    assert cover.timing == {
        "halftime": {"observed": 2, "backlog": 1, "delayed": 2, "unavailable": 0},
        "end 3Q": {"observed": 5, "backlog": 0, "delayed": 0, "unavailable": 0},
    }
    assert cover.to_dict()["timing"] == cover.timing
    assert (
        "halftime: 5 reached, 0 hindsight, 4 forecast, 4 graded, 0 pending "
        "(2 observed, 1 backlog, 2 delayed)"
    ) in str(cover)
    early = engine.coverage("nba", until=at(6700))
    assert early.timing["halftime"] == {"observed": 1, "backlog": 1, "delayed": 0, "unavailable": 0}

    # Faithful chooses among what the feed showed in play, and needs the rules to judge it.
    with pytest.raises(Unsupported):
        engine.events("nba", "pregame", faithful=True)
    with pytest.raises(Unsupported, match="no events of your own"):
        list(engine.replay("nba", as_of="halftime", events=["c1"], faithful=True))
    with pytest.raises(Unsupported, match="without event rules"):
        engine.events("plain", "halftime", faithful=True)
    with pytest.raises(Unsupported, match="without event rules"):
        engine.feed_health("plain", "c1")
    assert not engine.coverage("plain").timing


def test_a_feed_health_report_reads_one_game_s_collection_from_the_ledger(night):
    engine, keep, folder = night
    report = engine.feed_health("nba", "b1", keep=keep, translate=translate)
    assert report.event == EventKey.of(SCOPE, "b1") and report.basis == "recorded"
    assert report.collection == {
        "first": at(6605),
        "last": at(7906),
        "snapshots": 8,
        "recorded": True,
    }
    # Six plays and the three period starts read into them, into the third quarter.
    assert report.backlog == {"actions": 9, "elapsed": 1560.0, "period": 3, "home": 4, "away": 3}
    assert report.polls == {
        "asked": 8,
        "known": 8,
        "in_flight": 0,
        "untimed": 0,
        "by_status": {"taken": 8},
        "failed": 0.0,
        "first": at(6605),
        "last": at(7906),
    }
    assert report.gaps == {
        "n": 7,
        "min": 1.0,
        "median": 15.0,
        "p95": pytest.approx(585.0),
        "max": 585.0,
        "longest_from": at(6605),
    }
    # Four plays the source stamped arrived after the backlog, each five seconds on.
    assert report.delays == {"n": 4, "min": 5.0, "median": 5.0, "p95": 5.0, "max": 5.0, "ahead": 0}
    assert report.changes == {"inserted": 5, "corrected": 0, "moved": 0, "withdrawn": 0}
    assert report.scoreboard == {
        "compared": 8,
        "agree": 8,
        "disagree": 0,
        "leader": 0,
        "board_ahead": 0,
        "actions_ahead": 0,
        "widest": None,
    }
    assert report.moments == {
        "halftime": {
            "quality": "backlog",
            "at": at(6605),
            "home": 2,
            "away": 3,
            "before": None,
            "waited": None,
            "lag": None,
        },
        "end 3Q": {
            "quality": "observed",
            "at": at(7205),
            "home": 4,
            "away": 3,
            "before": at(7190),
            "waited": 15.0,
            "lag": 5.0,
        },
    }
    assert report.faithful == ("end 3Q",)
    assert report.reasons == {"halftime": "already passed when collection began"}
    assert report.final == {
        "first": at(7906),
        "first_score": [7, 3],
        "settled": at(7906),
        "changes_after": 0,
        "score": [7, 3],
        "revised": False,
        "watched": 0.0,
    }
    assert report.reconstruction == {
        "answers": 8,
        "distinct": 5,
        "checksum": 0,
        "unreadable": 0,
        "disagree": 0,
    }
    assert (report.illegal, report.notes, report.late) == (0, (), 120.0)
    text = str(report)
    for line in (
        "nba 2027 b1 by ",
        "backlog: 9 actions already there, 1560 s of play into period 3 at 4-3",
        "polls: 8 asked (8 taken), 0.0% failed",
        "delay from the source's time to receipt, 4 plays: min 5.0, median 5.0, p95 5.0, max 5.0 s",
        "scoreboard against actions at 8 receipts: 8 agree, 0 disagree",
        "halftime: backlog at 2026-11-02T00:50:05.000000Z, 2-3",
        "end 3Q: observed at 2026-11-02T01:00:05.000000Z, 4-3, 5.0 s after the source's time",
        "kept answers: 8 read (5 distinct), 0 failed their checksum, 0 unreadable, 0 disagree",
        "timing-faithful: end 3Q",
        "    halftime: already passed when collection began",
    ):
        assert line in text
    assert json.loads(json.dumps(report.to_dict()))["moments"]["halftime"]["quality"] == "backlog"
    # A game followed from before its first play has no backlog, and every moment asked of it.
    whole = engine.feed_health("nba", "c1", moments=["end 1Q", "halftime", "end 3Q", "4Q 02:00"])
    assert whole.backlog["actions"] == 2 and whole.backlog["elapsed"] == 0.0
    assert whole.faithful == ("end 1Q", "halftime", "end 3Q")
    # Nothing was played between two minutes from time and the end, so that came with it.
    assert whole.reasons == {"4Q 02:00": "first shown together with the result"}
    assert (whole.polls, whole.reconstruction) == (None, None)
    assert "backlog: none, the first answer held 2 actions and no play had run" in str(whole)
    late = engine.feed_health("nba", "e1")
    assert late.reasons == {"halftime": "shown more than 120 s behind"}
    assert engine.feed_health("nba", "e1", late=300).faithful == ("halftime", "end 3Q")

    # Bounded at a time, the report is the one a ledger that stopped there gives.
    seen = engine.feed_health("nba", "b1", keep=keep, translate=translate, until=at(7205))
    assert (seen.polls["asked"], seen.polls["last"]) == (3, at(7205))
    assert seen.reconstruction["answers"] == 3 and seen.gaps["n"] == 2
    cut = engine.feed_health("nba", "b1", until=at(7205))
    assert cut.final is None and cut.collection["last"] == at(7205) and "not shown over" in str(cut)
    with Ledger(folder / "cut.sqlite") as db:
        Feed(db).follow("b1", 5000, start=6, until=7205)
        other = Engine()
        other.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=db.view(SCOPE),
            source="espn",
            rules=BASKETBALL_RULES,
        )
        assert other.feed_health("nba", "b1", until=at(7205)) == cut
    with pytest.raises(Unsupported, match="holds no actions for b1 by"):
        engine.feed_health("nba", "b1", until=at(6604))
    with pytest.raises(Unsupported, match="holds no actions for zz"):
        engine.feed_health("nba", "zz")
    with pytest.raises(ValueError, match="Pass keep= with it"):
        engine.feed_health("nba", "b1", translate=translate)


def test_a_scoreboard_taken_back_is_compared_with_nothing(tmp_path):
    rows = plays()
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db, tmp_path / "kept")
        feed.show("h1", 5, rows[:1])
        feed.show("h1", 25, rows[:2], score=(2, 3))
        # The next answer has the plays and no scoreboard.
        more = translate(summary(rows[:3]), EventKey.of(SCOPE, "h1"))
        Intake(db, SCOPE, "espn").take("h1", more, received=at(705))
        db.append([Fact(scope=SCOPE, event_id="h1", source="espn", kind="scoreboard", revision=9,
                        basis="recorded", received_at=at(26), withdrawn=True, value=None)])  # fmt: skip
        engine = Engine()
        engine.register("nba", BASKETBALL, [tables()], view=db.view(SCOPE), source="espn",
                        rules=BASKETBALL_RULES)  # fmt: skip
        told = engine.feed_health("nba", "h1", until=at(900)).scoreboard
        # Two answers had a scoreboard to compare, and the third had none any more.
        assert (told["compared"], told["disagree"]) == (2, 1)
        assert told["widest"]["at"] == at(25)


def test_the_report_counts_failures_disagreement_and_what_changed_after_the_end(tmp_path):
    rows = plays()
    fixed = [dict(p) for p in rows]
    fixed[7] = espn(20, "Jump Shot", 4, "9:00", 2300, team="18", value=2, shot=True)
    keep = tmp_path / "kept"
    with Ledger(tmp_path / "follow.sqlite") as db:
        feed = Feed(db, keep)
        feed.show("h1", 5, rows[:1])
        # The scoreboard has a basket the play list has not, and names the other leader.
        feed.show("h1", 25, rows[:2], score=(2, 3))
        feed.show("h1", 30, URLError("down"))
        feed.show("h1", 40, b"<html>Service Unavailable</html>")
        feed.show("h1", 705, rows[:3])
        # The plays have the visitors ahead and the scoreboard has it level.
        feed.show("h1", 805, rows[:4], score=(3, 3))
        # And then it is the scoreboard that is behind.
        feed.show("h1", 1505, rows[:5], score=(2, 0))
        feed.show("h1", 1605, rows[:6])
        feed.show("h1", 2205, rows[:7])
        # Ahead again, by a basket that changes no lead.
        feed.show("h1", 2305, rows[:8], score=(9, 3))
        feed.show("h1", 2905, rows[:9])
        feed.show("h1", 2906, rows[:10])
        # After the end the source takes a point off a basket.
        feed.show("h1", 2950, fixed)
        # Another source's account of the same game, in the same ledger, is not this feed's.
        mirror = translate(summary(rows[:1]), EventKey.of(SCOPE, "h1"))
        Intake(db, SCOPE, "mirror").take("h1", mirror, received=at(1), board={"home": 9, "away": 9})
        engine = Engine()
        engine.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=db.view(SCOPE),
            source="espn",
            rules=BASKETBALL_RULES,
        )
        report = engine.feed_health("nba", "h1", keep=keep, translate=translate)
        assert report.polls["by_status"] == {"taken": 11, "failed": 1, "unreadable": 1}
        assert report.polls["failed"] == pytest.approx(1 / 13) and report.polls["asked"] == 13
        assert report.collection["snapshots"] == 11 and report.collection["first"] == at(5)
        # An answer that could not be read was still a look at the source.
        assert (report.gaps["n"], report.gaps["min"]) == (11, 1.0)
        assert report.gaps["longest_from"] == at(805)
        assert report.scoreboard == {
            "compared": 11,
            "agree": 7,
            "disagree": 4,
            "leader": 3,
            "board_ahead": 3,
            "actions_ahead": 1,
            "widest": {"at": at(25), "actions": [2, 0], "scoreboard": [2, 3]},
        }
        assert report.final == {
            "first": at(2906),
            "first_score": [7, 3],
            "settled": at(2950),
            "changes_after": 1,
            "score": [6, 3],
            "revised": True,
            "watched": 44.0,
        }
        assert report.changes["corrected"] == 1
        assert "score revised to 6-3, watched 44 s after" in str(report)
        assert "(3 scoreboard ahead, 1 actions ahead), 3 with a different leader or tie" in str(
            report
        )
        assert "polls: 13 asked (11 taken, 1 failed, 1 unreadable), 7.7% failed" in str(report)
        # Nothing was asked for eleven minutes before the half ended.
        assert report.moments["halftime"]["quality"] == "delayed"
        assert report.reasons["halftime"] == "shown more than 120 s behind"
        assert report.reconstruction == {
            "answers": 11,
            "distinct": 11,
            "checksum": 0,
            "unreadable": 0,
            "disagree": 0,
        }
        # A kept answer that is no longer the bytes it is named for is counted, not read.
        line = next(p for p in json.loads("[" + ",".join(open(keep / "polls.jsonl")) + "]"))
        (keep / "raw" / f"{line['sha256']}.gz").write_bytes(gzip.compress(b"{}"))
        spoiled = engine.feed_health("nba", "h1", keep=keep, translate=translate).reconstruction
        assert (spoiled["checksum"], spoiled["answers"], spoiled["disagree"]) == (1, 11, 0)
        # An answer that reduces to another score than the ledger held is a disagreement.
        actions, receipts = stored(db, "h1")
        seen = "2026-11-01T23:11:45Z"
        polls = [{"status": "taken", "sha256": "x", "asked": seen, "received": seen}]
        wrong = feed_health(
            BASKETBALL_RULES,
            actions,
            snapshots=receipts,
            polls=polls,
            read=lambda line: translate(summary(rows[:2]), EventKey.of(SCOPE, "h1")),
        )
        assert wrong.reconstruction["disagree"] == 1 and wrong.scoreboard is None
        with pytest.raises(ValueError, match="Pass polls with it"):
            feed_health(BASKETBALL_RULES, actions, read=lambda line: [])
        # A play dropped and shown again is withdrawn and then inserted, not corrected.
        back, _ = taken(tmp_path, "back", (805, rows[:4]), (900, rows[:3]), (1000, rows[:4]))
        assert [what for _, what, a in changes(back) if a.key == "401816"] == [
            "inserted",
            "withdrawn",
            "inserted",
        ]
        # A play that only changes its place is moved, as the intake counts it.
        with Ledger(tmp_path / "moved.sqlite") as other:
            intake = Intake(other, SCOPE, "espn")
            intake.take("g1", translate(summary(rows[:4]), GAME), received=at(805))
            swapped = [rows[1], rows[0], *rows[2:4]]
            did = intake.take("g1", translate(summary(swapped), GAME), received=at(900))
            kinds = [what for when, what, _ in changes(stored(other)[0]) if when == at(900)]
            assert did.moved >= 1 and did.withdrawn == 0
            assert sorted(kinds) == ["corrected"] * did.corrected + ["moved"] * did.moved
        # Each stored version is one change, counted as the intake counted it.
        assert [what for _, what, _ in changes(actions)].count("corrected") == 1
        assert len(changes(actions)) == len(actions)


def test_a_report_on_estimated_times_says_they_are_not_receipts():
    actions = espn_basketball(summary(plays()), GAME)
    report = feed_health(BASKETBALL_RULES, actions, moments=["halftime"])
    assert (report.basis, report.delays, report.faithful) == ("estimated", None, ())
    assert report.collection["recorded"] is False and report.collection["snapshots"] == 10
    assert report.moments["halftime"]["quality"] == "unavailable"
    assert report.reasons == {
        "halftime": "its times are not receipts, or the actions cannot place it"
    }
    assert "times are not receipts" in report.notes[0] and "note: the times" in str(report)
    assert report.final["score"] == [7, 3] and report.until == T + timedelta(seconds=2901)
    assert feed_health(BASKETBALL_RULES, actions, moments=["4Q 02:00"], until=at(1600)).moments == {
        "4Q 02:00": {"quality": None}
    }
    with pytest.raises(ValueError, match="no actions to report on"):
        feed_health(BASKETBALL_RULES, [])
    assert spread([]) is None
    assert spread([4.0, 1.0, 3.0, 2.0]) == {
        "n": 4,
        "min": 1.0,
        "median": 2.5,
        "p95": pytest.approx(3.85),
        "max": 4.0,
    }


FOLLOWED = os.environ.get("STATSEYE_FOLLOWED")
CLEVELAND = "61640f172fab4e390c2b6d13feef771238c9a009136b997c1b51e6fcbee1e02d"
"""The SHA-256 of the poll log's lines for the first game followed, 401910115, on its night."""


@pytest.mark.skipif(not FOLLOWED, reason="set STATSEYE_FOLLOWED to a follower's folder of answers")
def test_a_real_game_followed_from_its_third_quarter_is_rebuilt_and_reported(tmp_path):
    """San Antonio at Cleveland, 15 December 2026: 210 answers 20 seconds apart, the first
    in the third quarter. Rebuilt here from the kept answers alone, in a ledger of its own."""
    night = "2026-12-16T03:51:46Z"
    lines = [p for p in polls(FOLLOWED, "401910115") if p["asked"] < night]
    said = hashlib.sha256("\n".join(canonical(line) for line in lines).encode()).hexdigest()
    assert (len(lines), said) == (210, CLEVELAND)
    scope = Scope("basketball", "nba", "2027")
    with Ledger(tmp_path / "rebuilt.sqlite") as db:
        follower = Follower(Intake(db, scope, "espn"), translate, board=espn_board)
        taken = [p for p in retake(FOLLOWED, follower, events=["401910115"]) if p.asked < _t(night)]
        # What the night's follower wrote down of each answer is what taking it again does.
        counts = ("inserted", "corrected", "moved", "withdrawn", "unchanged")
        assert [(p.status, *(getattr(p.taken, c) for c in counts)) for p in taken] == [
            (line["status"], *(line[c] for c in counts)) for line in lines
        ]
        engine = Engine()
        engine.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=db.view(scope),
            source="espn",
            rules=BASKETBALL_RULES,
        )
        game = engine.event("nba", "401910115")
        state = game.state(night)
        assert (state.home, state.away, state.skipped, state.phase) == (113, 117, 0, "final")
        assert state.periods == ((34, 34), (25, 31), (28, 24), (26, 28))
        report = engine.feed_health(
            "nba",
            "401910115",
            keep=FOLLOWED,
            translate=translate,
            moments=["end 1Q", "halftime", "end 3Q", "4Q 02:00"],
            until=night,
        )
        assert report.collection == {
            "first": _t("2026-12-16T02:41:25.181818Z"),
            "last": _t("2026-12-16T03:51:45.191909Z"),
            "snapshots": 210,
            "recorded": True,
        }
        # It was joined 2:14 into the third quarter with the score level.
        assert report.backlog == {
            "actions": 273,
            "elapsed": 1574.0,
            "period": 3,
            "home": 67,
            "away": 67,
        }
        assert report.polls["by_status"] == {"taken": 210} and report.polls["failed"] == 0.0
        assert report.gaps["max"] < 20.5 and report.gaps["median"] == pytest.approx(20.2, abs=0.05)
        assert report.changes == {"inserted": 235, "corrected": 74, "moved": 0, "withdrawn": 6}
        delays = report.delays
        assert (delays["n"], delays["ahead"]) == (234, 0)
        assert [round(delays[k], 1) for k in ("min", "median", "p95", "max")] == [
            17.8,
            43.5,
            87.7,
            577.0,
        ]
        # The scoreboard and the play list are two accounts, and the scoreboard runs ahead.
        board = report.scoreboard
        assert (board["compared"], board["agree"], board["disagree"]) == (210, 156, 54)
        assert (board["leader"], board["board_ahead"], board["actions_ahead"]) == (11, 51, 2)
        seen = {label: row["quality"] for label, row in report.moments.items()}
        assert seen == {
            "end 1Q": "backlog",
            "halftime": "backlog",
            "end 3Q": "observed",
            "4Q 02:00": "observed",
        }
        half, third = report.moments["halftime"], report.moments["end 3Q"]
        assert (half["at"], half["home"], half["away"]) == (report.collection["first"], 59, 65)
        assert (third["at"], third["home"], third["away"]) == (
            _t("2026-12-16T03:05:55.353380Z"),
            87,
            89,
        )
        assert third["lag"] == pytest.approx(21.35, abs=0.01) and third["waited"] < 20.5
        assert report.faithful == ("end 3Q", "4Q 02:00")
        assert report.final["first"] == _t("2026-12-16T03:50:44.477430Z")
        assert (report.final["first_score"], report.final["revised"]) == ([113, 117], False)
        assert report.reconstruction == {
            "answers": 210,
            "distinct": 197,
            "checksum": 0,
            "unreadable": 0,
            "disagree": 0,
        }
        assert report.illegal == 0
        # The half-time decision is there to read, and says what it is.
        cover = engine.coverage("nba", until=night)
        assert cover.timing["halftime"] == {
            "observed": 0,
            "backlog": 1,
            "delayed": 0,
            "unavailable": 0,
        }
        assert cover.timing["end 3Q"]["observed"] == 1
        assert game.sighting("halftime", at=night).quality == "backlog"


def _t(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))
