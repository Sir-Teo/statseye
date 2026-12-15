"""One identity for a participant, competition or event across sources, as known at any time."""

import csv
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import QUARTERS, game
from test_engine_state import tables

from statseye import Ledger
from statseye.engine import BASKETBALL, Engine, EventKey
from statseye.engine.analytics import history
from statseye.engine.identity import Identity, Merged, Ref
from statseye.engine.past import Query, home_win, win_rate
from statseye.engine.rules import BASKETBALL_RULES

D = datetime(2026, 11, 1, 12, tzinfo=UTC)
DAY, HOUR = timedelta(days=1), timedelta(hours=1)
WHY = {"note": "stated in the test"}


def person(source, id):
    return Ref(source, "participant", id)


def test_a_source_s_names_are_kept_and_judgments_join_them(tmp_path):
    with pytest.raises(ValueError, match="a participant, a competition or an event"):
        Ref("alpha", "player", "p7")
    with pytest.raises(ValueError, match="not empty"):
        Ref("alpha", "participant", "")
    jo, other, club = person("alpha", "p7"), person("beta", "jo-smith"), person("alpha", "BOS")
    cup = Ref("alpha", "competition", "cup")
    assert jo.key.startswith("ref-") and jo.key != other.key and str(jo) == "alpha participant p7"
    key = EventKey("basketball", "nba", "2027", "g1")
    assert Ref.event("alpha", key) == Ref.event("alpha", tuple(key)) != Ref.event("beta", key)
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="test") as w:
            w.record(jo, name="J. Smith", born="1999-04-02")
            made = w.unite([jo], evidence=WHY, form="person", label="Jo Smith")
            assert made == w.unite([jo], evidence=WHY) and made.startswith("participant-")
            league = w.entity("competition", "nba", form="league", label="NBA")
            draw = w.entity("competition", "nba-cup", form="tournament", parent=league)
            # A judgment is about two things of one kind, and says why.
            with pytest.raises(ValueError, match="a participant and a competition are not one"):
                w.same(jo, cup, evidence=WHY)
            with pytest.raises(ValueError, match="a participant and a competition are not one"):
                w.same(made, league, evidence=WHY)
            with pytest.raises(ValueError, match="no entity nobody"):
                w.same(jo, "nobody", evidence=WHY)
            with pytest.raises(ValueError, match="about two things"):
                w.same(jo, jo, evidence=WHY)
            with pytest.raises(ValueError, match="needs its evidence"):
                w.same(jo, other, evidence={})
            for wrong in (0, 1.5, True, "high"):
                with pytest.raises(ValueError, match="above 0 and at most 1"):
                    w.same(jo, other, evidence=WHY, confidence=wrong)
            with pytest.raises(ValueError, match="nothing says"):
                w.apart(jo, other, evidence=WHY)
            with pytest.raises(ValueError, match="is a competition, not a participant"):
                w.entity("participant", "nba")
            with pytest.raises(ValueError, match="does not start with ref-"):
                w.entity("participant", "ref-1")
            with pytest.raises(ValueError, match="ends after it starts"):
                w.member(jo, club, start=D, end=D)
            with pytest.raises(ValueError, match="home or away"):
                w.appear(Ref.event("alpha", key), jo, side="left")
            with pytest.raises(ValueError, match="appears for no team but itself"):
                w.appear(Ref.event("alpha", key), club, side="home", team=club)
            with pytest.raises(ValueError, match="at most 64"):
                w.entity("participant", "x" * 65)
        first = w.receipt
        assert first is not None and first.inserted == 5
        # Saying it all again, as received at the same time, adds nothing.
        with registry.write(received=D, by="test") as w:
            w.record(jo, name="J. Smith", born="1999-04-02")
            w.unite([jo], evidence=WHY)
            w.same(jo, made, evidence=WHY)
            w.entity("competition", "nba", form="league", label="NBA")
        assert w.receipt is None and db.watermark == first.watermark
        # Said again later it is kept, and changes nothing. Less confidence does not weaken it.
        with registry.write(received=D + DAY, by="test") as w:
            w.record(jo, name="J. Smith", born="1999-04-02")
            w.same(jo, made, evidence=WHY, confidence=0.5)
        assert w.receipt.inserted == 2
        now = registry.at(D + DAY)
        assert now.identity(jo) == made and now.entity(jo).label == "Jo Smith"
        assert now.entity(jo).form == "person" and now.entity(other) is None
        assert now.identity(other) == other.key and not now.same(jo, other)
        assert now.name(jo) == "Jo Smith" and now.name(jo, "alpha") == "J. Smith"
        assert now.names(jo)[0].since == D and now.refs(made) == (jo,)
        assert now.lineage(draw) == ("nba-cup", "nba") and now.lineage("nba") == ("nba",)
        assert now.things("competition") == {"nba": (), "nba-cup": ()}
        assert now.unresolved("participant") == () and now.explain(jo)[0].evidence == WHY
        # Two sources' names for a competition, and a membership stated by mistake.
        theirs = Ref("beta", "competition", "National Basketball Association")
        with registry.write(received=D + 2 * DAY, by="test") as w:
            w.record(theirs, name="National Basketball Association")
            w.same(theirs, league, evidence={"same": "teams and season"})
            w.member(jo, club, start=D, source="alpha")
            w.member(jo, person("alpha", "NYK"), start=D, source="alpha")
        with registry.write(received=D + 3 * DAY, by="test") as w:
            w.never_member(jo, person("alpha", "NYK"), start=D, source="alpha")
        day2, day3 = registry.at(D + 2 * DAY), registry.at(D + 3 * DAY)
        assert day2.identity(theirs) == "nba" and day2.name(theirs) == "NBA"
        assert day2.name(theirs, "beta") == "National Basketball Association"
        assert day2.lineage(draw) == ("nba-cup", "nba") and not now.same(theirs, league)
        assert [len(r.teams(jo, D + DAY)) for r in (now, day2, day3)] == [0, 2, 1]
        assert day3.teams(jo, D + DAY)[0].team == club.key and day3.roster(club, D)[0].role is None
        # A side named again takes the old one's place. A player taken back is gone.
        game_ref = Ref.event("alpha", key)
        with registry.write(received=D + 4 * DAY, by="alpha feed") as w:
            w.schedule("alpha", key, home="BOS", away="NYK", competition="cup")
            w.appear(game_ref, jo, team=club, role="player", source="alpha")
        with registry.write(received=D + 5 * DAY, by="alpha feed") as w:
            w.schedule("alpha", key, home="LAL", away="NYK")
            w.never_appeared(game_ref, jo, source="alpha")
        day4, day5 = registry.at(D + 4 * DAY), registry.at(D + 5 * DAY)
        assert day4.sides(game_ref) == {"home": club.key, "away": person("alpha", "NYK").key}
        assert day5.sides(game_ref) == {
            "home": person("alpha", "LAL").key,
            "away": person("alpha", "NYK").key,
        }
        assert sorted(str(a.side) for a in day4.cast(game_ref)) == ["None", "away", "home"]
        assert sorted(a.side for a in day5.cast(game_ref)) == ["away", "home"]
        assert len(day4.appearances(jo)) == 1 and day5.appearances(jo) == ()
        assert day5.refs(cup) == (cup,)
        # Before anything was received there is nothing to know.
        before = registry.at(D - HOUR)
        assert before.identity(jo) == jo.key and before.things("participant") == {}
        with pytest.raises(ValueError, match="above 0 and at most 1"):
            registry.at(D, confidence=0)


def test_confidence_is_a_bar_set_when_reading(tmp_path):
    a, b, c, d = (person("s", name) for name in "abcd")
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="rule") as w:
            first = w.unite([a], evidence=WHY)
            second = w.unite([b], evidence=WHY)
            # A doubtful link first, then a certain one that says something else.
            w.same(a, b, evidence={"rule": "similar name"}, confidence=0.5, method="names")
            w.unite([a, d], evidence={"rule": "same passport"})
            w.same(c, d, evidence={"rule": "same club and shirt"}, confidence=0.8)
        sure, likely, loose = (registry.at(D, confidence=bar) for bar in (1.0, 0.8, 0.5))
        # What was said outright holds at every bar. A doubtful link never carries it further.
        assert sure.same(a, d) and not sure.same(a, b) and not sure.same(c, d)
        assert likely.same(a, c) and not likely.same(a, b)
        assert loose.same(a, b) and loose.same(b, c)
        assert sure.identity(d) == first and sure.identity(b) == second
        assert loose.identity(c) == min(first, second) and sure.identity(c) == c.key
        assert {r.id for r in (sure, likely, loose)}.__len__() == 3
        # Every judgment about the thing is told, the ones below the bar as well.
        told = sure.explain(a)
        assert sorted(step.confidence for step in told) == [0.5, 0.8, 1.0, 1.0]
        assert {step.method for step in told} == {"names", "manual"}
        # Taking the doubtful link back leaves the rest, and keeps the reason.
        with registry.write(received=D + DAY, by="review") as w:
            w.apart(a, b, evidence={"checked": "different birth dates"})
        after = registry.at(D + DAY, confidence=0.5)
        assert not after.same(a, b) and after.same(a, c)
        assert registry.at(D + HOUR, confidence=0.5).same(a, b)
        # An earlier reading tells only the judgments it had.
        assert [len(registry.at(D + n * HOUR).explain(a)) for n in (-1, 1, 24)] == [0, 4, 5]
        last = after.explain(a)[-1]
        assert (last.same, last.by, last.at) == (False, "review", D + DAY)
        assert last.evidence == {"checked": "different birth dates"}
        # Said again after being taken back, it holds again.
        with registry.write(received=D + 2 * DAY, by="review") as w:
            w.same(a, b, evidence={"checked": "one person after all"})
        assert registry.at(D + 2 * DAY).same(a, b) and not registry.at(D + DAY).same(a, b)


# One season as two sources tell it. A player is traded and renamed, and the sources' games
# and players are found to be the same ones only later.
TEAMS = {"BOS": "celtics", "NYK": "knicks", "LAL": "lakers"}
GAMES = {1: ("BOS", "NYK"), 2: ("BOS", "LAL"), 3: ("NYK", "BOS"), 4: ("LAL", "NYK")}
GAMES |= {5: ("LAL", "BOS"), 6: ("NYK", "LAL")}
PLAYED_FOR = {1: "BOS", 2: "BOS", 3: "BOS", 4: "LAL", 5: "LAL", 6: "LAL"}
CLOSER = (*QUARTERS[:3], [("away", 3, 119), ("home", 2, 40), ("home", 3, 3)])
TURNED = tuple([({"home": "away", "away": "home"}[s], p, c) for s, p, c in q] for q in QUARTERS)
JO, JO_BETA, SAM = person("alpha", "p7"), person("beta", "jo-smith"), person("alpha", "p9")


def alpha(n):
    return EventKey("basketball", "nba", "2027", f"a{n}")


def beta(n):
    return EventKey("basketball", "nba-beta", "2027", f"b{n}")


def told(source, n):
    return Ref.event(source, (alpha if source == "alpha" else beta)(n))


def club(source, name):
    return person(source, name if source == "alpha" else TEAMS[name])


def season(db) -> Identity:
    registry = Identity(db)
    with registry.write(received=D, by="alpha feed") as w:
        for n in range(1, 6):
            home, away = GAMES[n]
            w.schedule("alpha", alpha(n), home=home, away=away, starts=D + n * DAY)
        for name in TEAMS:
            w.record(club("alpha", name), name=name)
            w.unite([club("alpha", name)], evidence=WHY, form="team", label=name)
        w.record(JO, name="J. Smith")
        w.unite([JO], evidence=WHY, form="person")
        w.member(JO, club("alpha", "BOS"), start=D, role="guard", source="alpha")
        w.record(SAM, name="S. Jones")
        w.unite([SAM], evidence=WHY, form="person")
        w.member(SAM, club("alpha", "NYK"), start=D, role="center", source="alpha")
    with registry.write(received=D + DAY + HOUR, by="alpha feed") as w:
        w.appear(told("alpha", 1), SAM, team=club("alpha", "NYK"), role="player", source="alpha")
    # A mistake: two players judged to be one, and separated again the same day.
    with registry.write(received=D + 2.2 * DAY, by="matcher") as w:
        w.same(JO, SAM, evidence={"rule": "same surname initial and shirt"}, method="names")
    with registry.write(received=D + 2.6 * DAY, by="review") as w:
        w.apart(JO, SAM, evidence={"checked": "different clubs on the same night"})
    with registry.write(received=D + 1.5 * DAY, by="beta feed") as w:
        for n in range(2, 7):
            home, away = GAMES[n]
            if n == 5:
                # Beta lists this game's sides the other way round.
                home, away = away, home
            w.schedule("beta", beta(n), home=TEAMS[home], away=TEAMS[away], starts=D + n * DAY)
        for name in TEAMS:
            w.unite([club("alpha", name), club("beta", name)], evidence={"same": "city and league"})
        w.record(JO_BETA, name="Jo Smith")
        w.unite([JO_BETA], evidence=WHY, form="person")
    for n in range(1, 7):
        for source, late, who in (("alpha", HOUR, JO), ("beta", 2 * HOUR, JO_BETA)):
            if (source, n) in (("alpha", 6), ("beta", 1)):
                continue
            with registry.write(received=D + n * DAY + late, by=f"{source} feed") as w:
                team = club(source, PLAYED_FOR[n])
                w.appear(told(source, n), who, team=team, role="player", source=source)
    with registry.write(received=D + 3.5 * DAY, by="alpha feed") as w:
        w.member(JO, club("alpha", "BOS"), start=D, end=D + 3.5 * DAY, role="guard", source="alpha")
        w.member(JO, club("alpha", "LAL"), start=D + 3.5 * DAY, role="guard", source="alpha")
    with registry.write(received=D + 3.6 * DAY, by="beta feed") as w:
        w.member(JO_BETA, club("beta", "LAL"), start=D + 3.5 * DAY, role="guard", source="beta")
    with registry.write(received=D + 4.25 * DAY, by="alpha feed") as w:
        w.record(JO, name="Joseph Smith")
    with registry.write(received=D + 5.5 * DAY, by="matcher") as w:
        for n in range(2, 6):
            why = {"rule": "same teams and tip-off", "game": n}
            w.unite([told("alpha", n), told("beta", n)], evidence=why, method="schedule")
        # A mistake: two different games judged the same.
        w.same(told("alpha", 1), told("beta", 2), evidence={"rule": "same home team"}, method="x")
    with registry.write(received=D + 5.75 * DAY, by="review") as w:
        w.apart(told("alpha", 1), told("beta", 2), evidence={"checked": "a day apart"})
    with registry.write(received=D + 7 * DAY, by="review") as w:
        w.same(JO, JO_BETA, evidence={"checked": "same birth date and draft"})
    return registry


def histories(cutoff):
    one = [game(event=alpha(n), start=D + n * DAY) for n in range(1, 6)]
    two = [
        game(
            CLOSER if n == 4 else TURNED if n == 5 else QUARTERS,
            event=beta(n),
            start=D + n * DAY,
        )
        for n in range(2, 7)
    ]
    return {
        "alpha": history(BASKETBALL_RULES, one, until=cutoff),
        "beta": history(BASKETBALL_RULES, two, until=cutoff),
    }


def test_what_was_known_then_stays_known(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = season(db)
        bos, lal = (registry.at(D).identity(club("alpha", name)) for name in ("BOS", "LAL"))
        assert registry.at(D).entity(bos).label == "BOS" and bos != lal

        # The trade. Asked on day 3 where Jo will be on day 5, the answer is still Boston.
        def teams(known, on):
            return [m.team for m in registry.at(D + known * DAY).teams(JO, D + on * DAY)]

        assert teams(3, 5) == [bos] and teams(4, 5) == [lal] and teams(4, 2) == [bos]
        assert teams(4, 3.5) == [lal] and teams(9, 3.4) == [bos] and teams(9, -1) == []
        held = registry.at(D + 4 * DAY).memberships(JO)
        assert [(m.team, m.end, m.role, m.sources) for m in held] == [
            (bos, D + 3.5 * DAY, "guard", ("alpha",)),
            (lal, None, "guard", ("alpha",)),
        ]
        # The wrong merge. While it stood, the two players' teams and games were one player's.
        nyk = registry.at(D).identity(club("alpha", "NYK"))
        mixed, undone = registry.at(D + 2.4 * DAY), registry.at(D + 2.7 * DAY)
        assert mixed.same(JO, SAM) and not undone.same(JO, SAM)
        assert not registry.at(D + 2.1 * DAY).same(JO, SAM)
        assert {m.team for m in mixed.teams(JO, D + DAY)} == {bos, nyk}
        assert [m.team for m in undone.teams(JO, D + DAY)] == [bos]
        assert [m.team for m in undone.teams(SAM, D + DAY)] == [nyk]
        assert {a.team for a in mixed.appearances(SAM)} == {bos, nyk}
        assert [a.team for a in undone.appearances(SAM)] == [nyk]
        assert [(s.same, s.by) for s in undone.explain(SAM) if s.method != "manual"] == [
            (True, "matcher")
        ]
        assert undone.explain(SAM)[-1].evidence == {"checked": "different clubs on the same night"}
        # The rename. Each name is kept with the time it was received.
        assert registry.at(D + 4 * DAY).name(JO) == "J. Smith"
        assert [n.text for n in registry.at(D + 4 * DAY).known_as(JO)] == ["J. Smith"]
        late = registry.at(D + 5 * DAY)
        assert late.name(JO) == "Joseph Smith" and late.name(JO, "beta") is None
        assert [(n.text, n.since) for n in late.known_as(JO)] == [
            ("J. Smith", D),
            ("Joseph Smith", D + 4.25 * DAY),
        ]
        # The two sources' players are one person. Until that is received they are two.
        before, after = registry.at(D + 6.9 * DAY), registry.at(D + 7 * DAY)
        assert not before.same(JO, JO_BETA) and after.same(JO, JO_BETA)
        assert len(before.things("participant")) == 6 and len(after.things("participant")) == 5
        assert [len(r.roster(lal, D + 5 * DAY)) for r in (before, after)] == [2, 1]
        assert after.roster(lal, D + 5 * DAY)[0].sources == ("alpha", "beta")
        assert [n.text for n in after.known_as(JO_BETA)] == ["J. Smith", "Jo Smith", "Joseph Smith"]
        assert after.name(JO, "beta") == "Jo Smith" and after.refs(JO_BETA) == (JO, JO_BETA)
        assert [len(r.appearances(JO)) for r in (before, after)] == [5, 6]
        # A reading does not change. Nor does one taken again at the same cutoff later on,
        # as long as nothing received earlier is stored late.
        pin, was = db.watermark, before.id
        with registry.write(received=D + 9 * DAY, by="review") as w:
            w.apart(JO, JO_BETA, evidence={"checked": "two people after all"})
        assert before.same(JO, JO_BETA) is False and after.same(JO, JO_BETA)
        assert registry.at(D + 7 * DAY).same(JO, JO_BETA)
        assert not registry.at(D + 9 * DAY).same(JO, JO_BETA)
        # A reading is named by what it knew. Nothing it counts has changed, so nor has its name.
        assert registry.at(D + 6.9 * DAY).id == was == registry.at(D + 6.95 * DAY).id
        assert registry.at(D + 7 * DAY).id != was != registry.at(D + 6.9 * DAY, confidence=0.9).id
        # Stored late with an early receipt time, a judgment is seen at that time from now on.
        # Pinned to the batch it was taken at, the earlier reading is still what it was.
        with registry.write(received=D + 6 * DAY, by="backfill") as w:
            w.same(JO, person("gamma", "smith-j"), evidence={"file": "an old export"})
        again = registry.at(D + 6.9 * DAY)
        assert again.same(JO, person("gamma", "smith-j")) and again.id != was
        pinned = registry.at(D + 6.9 * DAY, watermark=pin)
        assert pinned.id == was and not pinned.same(JO, person("gamma", "smith-j"))
        assert pinned.things("participant") == before.things("participant")
        # Stored late, an old name does not hide the one received after it, nor an old
        # membership the trade, nor an old judgment the one that took it back.
        with registry.write(received=D + DAY, by="backfill") as w:
            w.record(JO, name="Smith, J.")
            w.member(JO, club("alpha", "BOS"), start=D, role="guard", source="alpha")
            w.same(JO, SAM, evidence={"file": "an old export"})
        now = registry.at(D + 10 * DAY)
        assert now.name(JO, "alpha") == "Joseph Smith" and not now.same(JO, SAM)
        assert [n.text for n in now.known_as(JO) if n.ref == JO] == [
            "J. Smith",
            "Smith, J.",
            "Joseph Smith",
        ]
        assert [m.team for m in now.teams(JO, D + 5 * DAY)] == [lal]
        early = registry.at(D + 1.5 * DAY)
        assert early.name(JO, "alpha") == "Smith, J." and early.same(JO, SAM)


def test_two_sources_make_one_history_at_every_cutoff(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = season(db)

        def merged(day, **how) -> Merged:
            cutoff = D + day * DAY
            return registry.at(cutoff, **how).merged(histories(cutoff))

        def numbers(m):
            return sorted(key.event_id for key in m.events)

        # Day 3.9: three games from alpha, two from beta, and nothing says any are the same.
        early = merged(3.9)
        assert numbers(early) == ["a1", "a2", "a3", "b2", "b3"] and early.shared == {}
        # Day 5.6: the games are matched, with one mistake that makes three games one.
        wrong = merged(5.6)
        assert numbers(wrong) == ["a1", "a3", "a4", "a5"]
        assert sorted(len(refs) for refs in wrong.shared.values()) == [2, 2, 2, 3]
        # Day 5.9: the mistake is taken back. Each game once, whichever source tells it.
        right = merged(5.9)
        assert numbers(right) == ["a1", "a2", "a3", "a4", "a5"] and len(right.shared) == 4
        assert right.history.origin[-1]["identity"] == right.reading.id
        # Day 6.5: the sixth game is only in beta.
        full = merged(6.5)
        assert numbers(full) == ["a1", "a2", "a3", "a4", "a5", "b6"]
        assert full.sources[beta(6)] == "beta" and full.sources[alpha(2)] == "alpha"
        assert full.history.describe(win_rate).figure("win_rate").n == 6
        # Beta first, and its games stand for the ones both tell.
        other = registry.at(D + 6.5 * DAY).merged(dict(reversed(histories(D + 6.5 * DAY).items())))
        assert numbers(other) == ["a1", "b2", "b3", "b4", "b5", "b6"]
        # The sources disagree on one final score. The game listed the other way round agrees.
        (differs,) = full.disagreements
        assert differs.event == full.events[alpha(4)]
        assert differs.finals == {told("alpha", 4): (11, 10), told("beta", 4): (13, 10)}
        assert set(differs.facing.values()) == {"same"}
        (same,) = other.disagreements
        assert same.finals == {told("beta", 4): (13, 10), told("alpha", 4): (11, 10)}
        # The fifth game's scores are 11-10 and 10-11 as listed, and the same once turned.
        assert full.facing[full.events[alpha(5)]] == {
            told("alpha", 5): "same",
            told("beta", 5): "reversed",
        }
        bos, lal = (full.reading.identity(club("beta", name)) for name in ("BOS", "LAL"))
        assert full.sides(alpha(5)) == {"home": lal, "away": bos}
        assert other.sides(beta(5)) == {"home": bos, "away": lal}
        # A team's games, by the side it had.
        assert numbers_of(full.involving(bos)) == ["a1", "a2", "a3", "a5"]
        assert numbers_of(full.involving(bos, side="home")) == ["a1", "a2"]
        assert numbers_of(full.involving(club("alpha", "LAL"), side="away")) == ["a2", "b6"]
        assert full.involving(bos, side="home").describe(home_win).figure("home_win").n == 2
        # A player's games. Until the two sources' players are known to be one, the sixth
        # game belongs to someone else.
        assert numbers_of(full.involving(JO)) == ["a1", "a2", "a3", "a4", "a5"]
        assert numbers_of(full.involving(JO_BETA)) == ["a2", "a3", "a4", "a5", "b6"]
        known = merged(7.5)
        assert numbers_of(known.involving(JO)) == ["a1", "a2", "a3", "a4", "a5", "b6"]
        assert numbers_of(known.involving(JO)) == numbers_of(known.involving(JO_BETA))
        # A player's side is the side of the team they appeared for, in every game they played.
        assert numbers_of(known.involving(JO, side="home")) == ["a1", "a2", "a4", "a5"]
        assert numbers_of(known.involving(JO, side="away")) == ["a3", "b6"]
        assert known.involving(JO, side="home").unknown == 0
        assert numbers_of(known.involving(SAM, side="away")) == ["a1"]
        # The same player, with the team of the time on each side of the trade.
        played = {key.event_id: known.team(JO, key) for key in known.events}
        assert played == {f"a{n}": ((bos,) if n < 4 else (lal,)) for n in range(1, 6)} | {
            "b6": (lal,)
        }
        # Asked again at the earlier cutoff, the engine still says what it knew then.
        assert numbers_of(merged(6.5).involving(JO)) == ["a1", "a2", "a3", "a4", "a5"]
        with pytest.raises(ValueError, match="whole histories of one sport"):
            full.reading.merged({"alpha": full.history.where(home_win)})
    # Sources that do not list their sides: a score can only be compared in either order.
    with Ledger(tmp_path / "bare.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="matcher") as w:
            w.unite([told("alpha", 1), told("beta", 1)], evidence=WHY)
            w.unite([told("alpha", 2), told("alpha", 3), told("beta", 2)], evidence=WHY)
            w.appear(told("alpha", 2), JO, role="player", source="alpha")
        ours = [game(event=alpha(1), start=D), game(event=alpha(2), start=D)]
        ours.append(game(CLOSER, event=alpha(3), start=D))
        theirs = [game(TURNED, event=beta(1), start=D), game(event=beta(2), start=D)]
        bare = registry.at(D).merged(
            {
                "alpha": history(BASKETBALL_RULES, ours),
                "beta": history(BASKETBALL_RULES, theirs),
            }
        )
        # 11-10 and 10-11 may be one result listed two ways. Nothing says, and it is told so.
        assert bare.facing[bare.events[alpha(1)]][told("beta", 1)] == "unknown"
        # One source telling an event twice, with two scores, disagrees with itself.
        (twice,) = bare.disagreements
        assert twice.finals == {
            told("alpha", 2): (11, 10),
            told("alpha", 3): (13, 10),
            told("beta", 2): (11, 10),
        }
        assert numbers(bare) == ["a1", "a2"] and len(bare.shared[twice.event]) == 3
        # With no sides on record, which side a player was on is unknown, not no.
        asked = bare.involving(JO, side="home")
        assert (len(asked), asked.unknown) == (0, 1) and len(bare.involving(JO)) == 1
    # A game one source has finished and the other is still telling is one finished game.
    with Ledger(tmp_path / "live.sqlite") as db:
        registry = Identity(db)
        done = history(BASKETBALL_RULES, [game(event=alpha(1), start=D)])
        going = history(BASKETBALL_RULES, [game(event=beta(1), start=D, end=False)])
        assert (len(done), going.unfinished) == (1, (beta(1),))
        apart = registry.at(D).merged({"beta": going, "alpha": done})
        assert (len(apart.history), apart.history.unfinished) == (1, (beta(1),))
        with registry.write(received=D, by="matcher") as w:
            w.unite([told("alpha", 1), told("beta", 1)], evidence=WHY)
        one = registry.at(D).merged({"beta": going, "alpha": done})
        assert (numbers(one), one.history.unfinished, one.sources) == (
            ["a1"],
            (),
            {alpha(1): "alpha"},
        )
        with pytest.raises(ValueError, match="at least one"):
            full.reading.merged({})


def test_the_engine_merges_what_it_reads_from_two_ledgers(tmp_path):
    with (
        Ledger(tmp_path / "identity.sqlite") as db,
        Ledger(tmp_path / "alpha.sqlite") as one,
        Ledger(tmp_path / "beta.sqlite") as two,
    ):
        registry = season(db)
        engine = Engine()
        for ledger, source, make, numbers in (
            (one, "alpha", alpha, range(1, 6)),
            (two, "beta", beta, range(2, 7)),
        ):
            games = [
                game(
                    CLOSER
                    if (source, n) == ("beta", 4)
                    else TURNED
                    if (source, n) == ("beta", 5)
                    else QUARTERS,
                    event=make(n),
                    start=D + n * DAY,
                )
                for n in numbers
            ]
            ledger.append([action.fact(source) for actions in games for action in actions])
            scope = games[0][0].fact(source).scope
            engine.register(
                f"{source}-nba",
                BASKETBALL,
                [tables()],
                view=ledger.view(scope),
                source=source,
                rules=BASKETBALL_RULES,
            )
        for day in (0.5, 2.5, 3.9, 5.6, 5.9, 6.5, 7.5):
            cutoff = D + day * DAY
            reading = registry.at(cutoff)
            read = engine.merged(reading, "alpha-nba", "beta-nba")
            direct = reading.merged(histories(cutoff))
            # The one cutoff bounds the games and the identities alike.
            assert read.events == direct.events and read.sources == direct.sources
            assert [g.final for g in read.history.games] == [g.final for g in direct.history.games]
            assert read.disagreements == direct.disagreements and read.shared == direct.shared
            assert read.history.until == cutoff
            assert numbers_of(read.involving(JO)) == numbers_of(direct.involving(JO))
        assert len(engine.merged(registry.at(D + 7.5 * DAY), "beta-nba").history) == 5
        with pytest.raises(ValueError, match="at least one competition"):
            engine.merged(registry.at(D))


def test_a_stored_question_about_a_participant_is_asked_again_and_answered_the_same(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = season(db)
        cutoff = D + 7.5 * DAY
        merged = registry.at(cutoff).merged(histories(cutoff))
        home = merged.involves(JO, side="home")
        told_then = merged.history.where(merged.involves(JO)).group_by(home).describe(win_rate)
        stored = json.loads(json.dumps(told_then.to_dict()))
        assert stored["source"]["ledgers"][-1]["identity"] == merged.reading.id
        pin = db.watermark
        # More is received and stored, some of it late with an early receipt time.
        with registry.write(received=D + 8 * DAY, by="review") as w:
            w.apart(JO, JO_BETA, evidence={"checked": "two people after all"})
        with registry.write(received=D + 2 * DAY, by="backfill") as w:
            w.appear(told("beta", 6), JO, team=club("alpha", "NYK"), role="player", source="alpha")

        def again(reading):
            once_more = reading.merged(histories(cutoff))
            fields = [once_more.involves(JO), once_more.involves(JO, side="home")]
            return Query.of(stored["definition"], custom=fields).run(once_more.history)

        # Read as it stood then, the question rebuilds from its stored definition and the
        # answer is the same to the last figure.
        same = again(registry.at(cutoff, watermark=pin))
        assert json.loads(json.dumps(same.to_dict())) == stored and same.id == told_then.id
        # Read now, the late statement is counted: the reading has another name, and the
        # stored question does not pass for one about it.
        with pytest.raises(ValueError, match="Pass it again as custom"):
            again(registry.at(cutoff))
        assert registry.at(cutoff).id != merged.reading.id


def numbers_of(history):
    return sorted(game.event.event_id for game in history.games)


NODES = [person(f"s{i % 2}", f"n{i}") for i in range(6)]
BARS = (0.3, 0.6, 1.0)
OPS = st.one_of(
    st.tuples(st.just("same"), st.integers(0, 7), st.integers(0, 7), st.sampled_from(BARS)),
    st.tuples(st.just("apart"), st.integers(0, 7), st.integers(0, 7), st.just(1.0)),
    st.tuples(
        st.just("unite"),
        st.lists(st.integers(0, 5), min_size=1, max_size=3, unique=True),
        st.just(0),
        st.sampled_from(BARS),
    ),
)


def run(db, ops, upto=None):
    """Apply judgments an hour apart. Returns the registry and the batch after each."""
    registry = Identity(db)
    with registry.write(received=D, by="setup") as w:
        things = [*NODES, w.entity("participant", "e0"), w.entity("participant", "e1")]
    marks = []
    for hour, (kind, first, second, confidence) in enumerate(ops[:upto], 1):
        with registry.write(received=D + hour * HOUR, by="test") as w:
            try:
                if kind == "unite":
                    w.unite([NODES[i] for i in first], evidence=WHY, confidence=confidence)
                elif kind == "same":
                    w.same(things[first], things[second], evidence=WHY, confidence=confidence)
                else:
                    w.apart(things[first], things[second], evidence=WHY)
            except ValueError:
                pass
        marks.append(db.watermark)
    return registry, things, marks


def expected(ops, bar):
    """What is one thing, worked out a second way: every judgment kept in a table and searched."""
    key = [n.key for n in NODES] + ["e0", "e1"]
    said, entities = {}, {"e0", "e1"}

    def joined(pair, least):
        cut = max((hour for hour, same, _ in said[pair] if not same), default=-1)
        held = [c for hour, same, c in said[pair] if same and hour > cut]
        return bool(held) and max(held) >= least

    def reach(start, least):
        seen, queue = set(start), list(start)
        while queue:
            at = queue.pop()
            for pair in said:
                if at in pair and joined(pair, least):
                    for other in pair - seen:
                        seen.add(other)
                        queue.append(other)
        return seen

    for hour, (kind, first, second, confidence) in enumerate(ops, 1):
        if kind == "same" and first != second:
            said.setdefault(frozenset((key[first], key[second])), []).append(
                (hour, True, confidence)
            )
        elif kind == "apart":
            pair = frozenset((key[first], key[second]))
            if pair in said:
                said[pair].append((hour, False, 1.0))
        elif kind == "unite":
            names = sorted(NODES[i] for i in first)
            for other in names[1:]:
                said.setdefault(frozenset((names[0].key, other.key)), []).append(
                    (hour, True, confidence)
                )
            if not reach([n.key for n in names], 0) & entities:
                made = f"participant-{names[0].key[4:20]}"
                entities.add(made)
                said.setdefault(frozenset((names[0].key, made)), []).append(
                    (hour, True, confidence)
                )
    found = {}
    for node in [*key, *sorted(entities - {"e0", "e1"})]:
        group = reach([node], bar)
        found[node] = min(group & entities) if group & entities else min(group)
    return found


@given(st.lists(OPS, max_size=12), st.data())
@settings(max_examples=120, deadline=None)
def test_a_reading_is_what_a_registry_that_stopped_there_would_say(tmp_path_factory, ops, data):
    folder = tmp_path_factory.mktemp("identity")
    with Ledger(folder / "whole.sqlite") as db:
        registry, things, marks = run(db, ops)
        stop = data.draw(st.integers(0, len(ops)))
        cutoff = D + stop * HOUR
        for bar in BARS:
            now = registry.at(cutoff, confidence=bar)
            want = expected(ops[:stop], bar)
            got = {node: now.identity(node) for node in want}
            # Joined by judgments received by then and trusted enough, and named alike.
            assert got == want
            # A registry that only ever held what had been received by then says the same.
            with Ledger(folder / f"part-{bar}.sqlite") as short:
                stopped, _, _ = run(short, ops, stop)
                then = stopped.at(D + 99 * DAY, confidence=bar)
                assert {node: then.identity(node) for node in want} == got
            (folder / f"part-{bar}.sqlite").unlink()
            # Pinned to the batch of that time, with no cutoff to speak of, the same again.
            pin = marks[stop - 1] if stop else 1
            fixed = registry.at(D + 99 * DAY, confidence=bar, watermark=pin)
            assert {node: fixed.identity(node) for node in want} == got
            # Every name stands in exactly one thing.
            groups = now.things("participant")
            names = [ref for refs in groups.values() for ref in refs]
            assert sorted(names) == sorted(set(names))
            assert all(now.identity(ref) == id for id, refs in groups.items() for ref in refs)
        # The same statements stored in another order, in other batches, read the same at
        # every cutoff and go by the same name.
        facts = list(db.view(registry.scope).at(D + 99 * DAY))
        data.draw(st.randoms(use_true_random=False)).shuffle(facts)
        cuts = sorted(data.draw(st.sets(st.integers(1, max(1, len(facts) - 1)), max_size=3)))
        with Ledger(folder / "shuffled.sqlite") as other:
            for low, high in zip([0, *cuts], [*cuts, len(facts)], strict=True):
                other.append(facts[low:high])
            mixed = Identity(other)
            for hour in range(len(ops) + 1):
                for bar in BARS:
                    here = registry.at(D + hour * HOUR, confidence=bar)
                    there = mixed.at(D + hour * HOUR, confidence=bar)
                    assert here.id == there.id
                    assert all(here.identity(t) == there.identity(t) for t in things)
        # A higher bar only ever splits what a lower one joins.
        low, high = (registry.at(cutoff, confidence=bar) for bar in (BARS[0], BARS[-1]))
        for a in things:
            for b in things:
                assert low.same(a, b) or not high.same(a, b)


ARCHIVE = os.environ.get("STATSEYE_TENNIS_POINTS")
PINNED = {
    "rows": 74017,
    1.0: 73165,
    0.9: 73074,
    0.5: 73002,
}


@pytest.mark.skipif(not ARCHIVE, reason="set STATSEYE_TENNIS_POINTS to a point-by-point archive")
def test_repeated_rows_of_a_real_archive_are_kept_and_resolved_as_events(tmp_path):
    """Every row is stored as the source gave it. Which rows are one match is judged apart."""
    rows = {}
    from test_engine_tennis_archive import pinned

    for path in sorted(Path(ARCHIVE).glob("pbp_matches_*.csv")):
        # Only the bytes the figures were counted from.
        with open(
            pinned(ARCHIVE, path.name), newline="", encoding="utf-8", errors="replace"
        ) as file:
            for number, row in enumerate(csv.DictReader(file)):
                rows[Ref("pointbypoint", "event", f"{path.name}:{number}")] = row
    alike, played, either = {}, {}, {}
    for ref, row in rows.items():
        alike.setdefault(tuple(row.values()), []).append(ref)
        day = (row["date"], row["server1"], row["server2"])
        played.setdefault((*day, row["pbp"], row["score"], row["winner"]), []).append(ref)
        either.setdefault((row["date"], *sorted(day[1:])), []).append(ref)
    # The archive has no receipt times. The registry is told when it reads the files: now.
    received = datetime.now(UTC)
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db, "tennis")
        with registry.write(received=received, by="archive", whole=True) as w:
            for ref, row in rows.items():
                w.record(ref, name=row["tny_name"], date=row["date"], score=row["score"])
        stored = db.watermark
        with registry.write(received=received, by="rules", whole=True) as w:
            for group in alike.values():
                w.unite(group, evidence={"rule": "the same row, field for field"}, method="row")
            for group in played.values():
                why = {"rule": "same day, players, winner, points and score"}
                w.unite(group, evidence=why, confidence=0.9, method="match")
            for group in either.values():
                # Not the same account of a match. One match told twice, or two matches.
                why = {"rule": "same day and the same two players"}
                w.unite(group, evidence=why, confidence=0.5, method="pairing")
        found = {"rows": len(rows)}
        for bar in (1.0, 0.9, 0.5):
            reading = registry.at(received, confidence=bar)
            events = reading.things("event")
            found[bar] = len(events)
            # No row is lost or changed by being judged the same as another.
            assert sum(len(refs) for refs in events.values()) == len(rows)
        # Before the judgments, every row was its own event. That reading is still there.
        assert len(registry.at(received, watermark=stored).things("event")) == len(rows)
        assert found[1.0] == len(alike) and found[0.5] == len(either)
        print(found)
        if found["rows"] == PINNED["rows"]:
            assert found == PINNED
