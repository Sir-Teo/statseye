"""A competition frozen at a cutoff: each fixture once, what is missing named, nothing made up."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from test_engine_grammar import game

from statseye import Ledger
from statseye.core import Fact, Scope
from statseye.engine import Engine, EventKey
from statseye.engine.future import Ambiguous, Unsupported
from statseye.engine.identity import Identity, Ref
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import (
    Competition,
    Feed,
    Fixture,
    Listing,
    Ranking,
    Result,
    Season,
    Team,
    freeze,
    read_result,
)
from statseye.engine.season.feeds import named

D = datetime(2026, 11, 1, 12, tzinfo=UTC)
DAY, HOUR = timedelta(days=1), timedelta(hours=1)
WHY = {"note": "stated in the test"}
TEAMS = ("ANT", "BEE", "CAT", "DOG")
ROUND = [
    ("ANT", "BEE"),
    ("CAT", "DOG"),
    ("ANT", "CAT"),
    ("BEE", "DOG"),
    ("ANT", "DOG"),
    ("BEE", "CAT"),
]
SCOPE = Scope("basketball", "toy", "2027")


def toy(**more):
    """Four teams that meet once each."""
    fields = dict(
        sport="basketball",
        key="toy",
        season="2027",
        version="toy.1",
        teams=tuple(Team(t) for t in TEAMS),
        games=3,
        ranking=Ranking(two=("each_other",), many=("each_other",)),
    )
    return Competition(**{**fields, **more})


def listed(i, home=None, away=None, *, source="alpha", day=None, **more):
    """One of the six games, a day apart from D + 1, unless told otherwise."""
    fields = dict(home=home or ROUND[i][0], away=away or ROUND[i][1])
    starts = (
        None
        if day is None and more.pop("undated", False)
        else D + (i + 1 if day is None else day) * DAY
    )
    return Listing(source=source, id=f"g{i}", starts=starts, **{**fields, **more})


def said(event, kind, value, at, *, source="alpha", revision=1, **more):
    fields = dict(scope=SCOPE, basis="recorded", received_at=at)
    return Fact(
        event_id=event,
        source=source,
        kind=kind,
        revision=revision,
        value=value,
        **{**fields, **more},
    )


def planned(event, home, away, starts, at, status="scheduled", **more):
    value = {"status": status, "participants": [home, away], "neutral": False}
    if starts is not None:
        value["starts_at"] = starts
    return said(event, "schedule", value, at, **more)


def scored(event, points, at, **more):
    value = {"teams": {team: {"pts": n} for team, n in points.items()}}
    return said(event, "result", value, at, **more)


class Desk:
    """A ledger of two sources' facts, a registry of who is who, and an engine over both."""

    def __init__(self, folder):
        self.folder = folder
        self.facts = Ledger(folder / "facts.sqlite")
        self.names = Ledger(folder / "identity.sqlite")
        self.registry = Identity(self.names)

    def engine(self, watermark=None, **more):
        view = self.facts.view(SCOPE, watermark=watermark)
        engine = Engine()
        engine.register_season(
            toy(), [Feed(view, "alpha"), Feed(view, "beta")], identity=self.registry, **more
        )
        return engine

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.facts.close()
        self.names.close()


@pytest.fixture
def desk(tmp_path):
    with Desk(tmp_path) as held:
        yield held


def person(source, id):
    return Ref(source, "participant", id)


def event(source, id):
    return Ref.event(source, EventKey(*(SCOPE.sport, SCOPE.competition, SCOPE.season), id))


def furnish(desk):
    """Alpha lists all six games, beta three of them under names of its own.

    The second game of beta's is listed the other way round. By day
    three the first result is corrected, the fourth game is put off, a
    player has changed teams, and nobody yet knows who beta's ``dogs`` are.
    """
    with desk.registry.write(received=D, by="test") as w:
        for team in TEAMS:
            w.entity("participant", team, form="team")
            w.same(person("alpha", team.lower()), team, evidence=WHY)
            if team != "DOG":
                w.same(person("beta", f"{team.lower()}s"), team, evidence=WHY)
        for mine, theirs in (("g0", "x0"), ("g1", "x1"), ("g2", "x2")):
            w.same(event("alpha", mine), event("beta", theirs), evidence=WHY)
        w.entity("participant", "jo", form="person")
        w.member("jo", "ANT", start=D, end=D + 2 * DAY)
    with desk.registry.write(received=D + 2 * DAY, by="test") as w:
        w.member("jo", "BEE", start=D + 2 * DAY)
    facts = [
        planned(f"g{i}", a.lower(), b.lower(), D + (i + 1) * DAY, D)
        for i, (a, b) in enumerate(ROUND)
    ]
    facts += [
        planned("x0", "ants", "bees", D + DAY, D, source="beta"),
        planned("x1", "dogs", "cats", D + 2 * DAY, D, source="beta"),
        planned("x2", "cats", "ants", D + 3 * DAY, D, source="beta"),
        scored("g0", {"ant": 90, "bee": 100}, D + DAY + 3 * HOUR),
        scored("g0", {"ant": 101, "bee": 100}, D + DAY + 5 * HOUR, revision=2),
        scored("x0", {"ants": 101, "bees": 100}, D + DAY + 6 * HOUR, source="beta"),
        scored("x1", {"dogs": 80, "cats": 95}, D + 2 * DAY + 3 * HOUR, source="beta"),
        planned("g3", "bee", "dog", None, D + 2.5 * DAY, "postponed", revision=2),
        scored("x2", {"cats": 88, "ants": 99}, D + 3 * DAY + 3 * HOUR, source="beta"),
    ]
    desk.facts.append(facts)


def test_everything_at_once_and_nothing_later_changes_it(desk):
    furnish(desk)
    early = D + DAY + 4 * HOUR
    cut = D + 3.5 * DAY
    engine = desk.engine()
    first, held = engine.season("toy", "2027", as_of=early), engine.season("toy", as_of=cut)
    # The result first given, then the one that replaced it.
    assert first.fixture("g0").result == Result(-1, 90, 100) and first.rosters == {"ANT": ["jo"]}
    assert held.fixture("g0").result == Result(1, 101, 100) and held.rosters == {"BEE": ["jo"]}
    # Beta's games are alpha's, counted once, and a listing the other way round is turned.
    assert [f.id for f in held.fixtures] == [f"g{i}" for i in range(6)]
    assert held.fixture("g0").sources == ("alpha", "beta")
    turned = held.fixture("g2")
    assert turned.result == Result(1, 99, 88) and turned.sides == ("ANT", "CAT")
    assert turned.notes == ("beta lists the sides the other way round",)
    # Nobody yet says who the dogs are, so beta's result has no sides.
    dogs = held.fixture("g1")
    assert dogs.status == "unresolved" and dogs.result is None
    assert "beta gives a result with the sides unknown" in dogs.notes
    assert held.fixture("g3").status == "postponed" and held.fixture("g3").starts is None
    assert [f.status for f in held.fixtures[4:]] == ["upcoming", "upcoming"]
    table = held.table()
    assert (table["ANT"].won, table["ANT"].lost, table["ANT"].margin) == (2, 0, 12)
    assert (table["BEE"].lost, table["CAT"].lost, table["DOG"].played) == (1, 1, 0)
    audit = held.audit()
    assert audit.statuses == {"settled": 2, "upcoming": 2, "postponed": 1, "unresolved": 1}
    assert not audit.ready and audit.blocks == ("1 fixtures are unresolved",)
    assert not audit.short and not audit.over and audit.prospective
    # More is learned: who the dogs are, a new date, and a correction of long ago.
    ids = first.id, held.id
    mark, known = desk.facts.watermark, desk.names.watermark
    with desk.registry.write(received=D + 5 * DAY, by="test") as w:
        w.same(person("beta", "dogs"), "DOG", evidence=WHY)
    desk.facts.append(
        [
            planned("g3", "bee", "dog", D + 9 * DAY, D + 4 * DAY, revision=3),
            scored("g0", {"ant": 102, "bee": 100}, D + 4 * DAY, revision=3),
            scored("x0", {"ants": 102, "bees": 100}, D + 5 * DAY, source="beta", revision=2),
            planned("g4", "ant", "dog", None, D + 4 * DAY, "cancelled", revision=2),
        ]
    )
    again = desk.engine()
    assert (again.season("toy", as_of=early).id, again.season("toy", as_of=cut).id) == ids
    # While only one source has corrected the score, the two disagree.
    between = again.season("toy", as_of=D + 4 * DAY).fixture("g0")
    assert between.notes == ("alpha and beta give different results",) and between.result is None
    later = again.season("toy", as_of=D + 6 * DAY)
    assert later.fixture("g1").result == Result(1, 95, 80) and later.id not in ids
    assert later.fixture("g1").notes == ("beta lists the sides the other way round",)
    assert later.fixture("g3").status == "upcoming" and later.fixture("g3").starts == D + 9 * DAY
    assert later.fixture("g4").status == "canceled" and not later.fixture("g4").remaining
    # A game called off is no longer owed, and is not made up.
    assert later.audit().short == {} and later.fixture("g0").result.margin == 2
    # A fact stored late about a time before the cutoff does change a fresh reading, and
    # the watermark from before it was stored gives the first answer again.
    desk.facts.append([scored("g1", {"cat": 70, "dog": 71}, D + 2 * DAY + 4 * HOUR)])
    moved = desk.engine().season("toy", as_of=cut)
    # Alpha names both sides, so its result stands, with beta's still noted.
    assert moved.id != held.id and moved.fixture("g1").result == Result(-1, 70, 71)
    assert "beta gives a result with the sides unknown" in moved.fixture("g1").notes
    assert desk.engine(watermark=mark).season("toy", as_of=cut).id == held.id
    assert engine.season("toy", as_of=cut).id == held.id
    assert engine.season("toy", as_of=cut).origin["feeds"][0]["watermark"] == mark
    assert desk.registry.at(cut, watermark=known).id == held.origin["identity"]


def test_an_engine_reads_the_names_it_was_opened_with(desk):
    furnish(desk)
    engine, cut = desk.engine(), D + 3.5 * DAY
    held = engine.season("toy", as_of=cut)
    # Received before the cutoff, and stored after the engine was opened.
    with desk.registry.write(received=D + DAY, by="test") as w:
        w.same(person("beta", "dogs"), "DOG", evidence=WHY)
    assert engine.season("toy", as_of=cut).id == held.id
    assert desk.engine().season("toy", as_of=cut).fixture("g1").status == "settled"


def test_an_alias_below_the_confidence_asked_for_is_not_used(desk):
    furnish(desk)
    with desk.registry.write(received=D + DAY, by="test") as w:
        w.same(person("beta", "dogs"), "DOG", evidence=WHY, confidence=0.8)
    engine, cut = desk.engine(), D + 3.5 * DAY
    assert engine.season("toy", as_of=cut).fixture("g1").status == "unresolved"
    held = engine.season("toy", as_of=cut, confidence=0.7)
    assert held.fixture("g1").result == Result(1, 95, 80) and held.audit().ready


def test_a_game_under_way_is_neither_played_nor_to_be_played(tmp_path):
    actions = game(event=EventKey("basketball", "toy", "2027", "g0"), start=D + DAY)
    with Ledger(tmp_path / "x.sqlite") as db:
        db.append([planned("g0", "ANT", "BEE", D + DAY, D)])
        db.append([a.fact("plays") for a in actions])
        view = db.view(SCOPE)

        def at(cutoff, **more):
            engine = Engine()
            feed = Feed(view, "alpha", rules=BASKETBALL_RULES, actions="plays", **more)
            engine.register_season(toy(games=None), [feed])
            return engine.season("toy", as_of=cutoff)

        half = actions[len(actions) // 2].available_at
        assert at(D).fixture("g0").status == "upcoming"
        live = at(half)
        assert live.fixture("g0").status == "in_progress" and live.remaining
        assert live.audit().in_progress == ("g0",) and not live.audit().ready
        assert "need a forecast from where they stand" in live.audit().blocks[0]
        # The play list alone shows it over, before any result is received.
        done = at(actions[-1].available_at).fixture("g0")
        assert done.status == "settled" and done.result == Result(1, 11, 10)
        assert done.known_at == actions[-1].available_at
        # An action nobody can read: under way for all that is known.
        bad = said("g0", "action", {"kind": "mystery"}, half, source="plays", subject="odd")
        db.append([bad])
        view = db.view(SCOPE)
        assert at(actions[-1].available_at).fixture("g0").status == "in_progress"


def season(*listings, cutoff=D, **more):
    return freeze(toy(**more), listings, cutoff)


def statuses(*listings, **more):
    held = season(*listings, **more)
    return held.fixtures[0].status, held.fixtures[0].notes


def test_what_is_not_clear_is_said_not_settled():
    late = D + 2 * DAY
    done = dict(status="final", result=Result.score(100, 90))
    assert statuses(listed(0, **done), cutoff=late) == ("settled", ())
    # Two sources, one game.
    other = listed(0, source="beta", status="final", result=Result.score(90, 100))
    status, notes = statuses(listed(0, **done), other, cutoff=late)
    assert status == "unresolved" and notes == ("alpha and beta give different results",)
    winner = listed(0, source="beta", status="final", result=Result(1))
    assert statuses(listed(0, **done), winner, cutoff=late)[0] == "settled"
    held = season(
        listed(0, status="final", result=Result(1)), listed(0, source="beta", **done), cutoff=late
    )
    assert held.fixtures[0].result == Result(1, 100, 90)
    # The same winner by another score is a different result.
    near = listed(0, source="beta", status="final", result=Result.score(100, 91))
    assert statuses(listed(0, **done), near, cutoff=late)[0] == "unresolved"
    wrong = listed(0, "CAT", "DOG", source="beta")
    assert "beta gives it other teams" in statuses(listed(0), wrong)[1]
    for said_, word in (("postponed", "postponed"), ("cancelled", "cancelled")):
        status, notes = statuses(listed(0, status=said_, result=Result(1)), cutoff=late)
        assert status == "unresolved" and f"alpha has it {word} and it has a result" in notes
    assert "passed, with nothing heard" in statuses(listed(0), cutoff=late)[1][0]
    assert "over, with no result" in statuses(listed(0, status="final"), cutoff=late)[1][0]
    assert "stands for none of the teams" in statuses(listed(0, "EEL"))[1][0]
    assert statuses(listed(0, "BEE", "BEE"))[1] == ("both sides are the same team",)
    level = listed(0, status="final", result=Result(0, 90, 90))
    assert "without draws" in statuses(level, cutoff=late)[1][0]
    assert statuses(level, cutoff=late, draws=True)[0] == "settled"
    assert statuses(listed(0, undated=True)) == ("upcoming", ("it has no date",))
    # One has not heard that it began, the other has.
    assert statuses(listed(0), listed(0, source="beta", status="started"))[0] == "in_progress"
    # A result whose sides nobody can place leaves the game open.
    lost = Listing(source="beta", id="g0", home="x", away="y", result=Result(1))
    status, notes = statuses(listed(0, undated=True), lost)
    assert status == "unresolved" and notes[0] == "beta gives a result with the sides unknown"
    # Who plays is not known yet, which is not a missing game and not a bye.
    slot = Listing(source="alpha", id="p1", home="ANT", away=None, starts=D + DAY, stage="final")
    assert statuses(slot)[0] == "conditional"
    spare = Listing(
        source="alpha", id="p1", home="ANT", away="BEE", starts=D + DAY, conditional=True
    )
    assert statuses(spare)[0] == "conditional"


def test_two_games_of_one_pair_on_one_day_are_doubted():
    near = Listing(source="beta", id="z9", home="BEE", away="ANT", starts=D + DAY + HOUR)
    held = season(listed(0), near, games=None)
    assert [f.status for f in held.fixtures] == ["unresolved"] * 2
    assert "may be the same game as z9" in held.fixture("g0").notes[0]
    apart = Listing(source="beta", id="z9", home="BEE", away="ANT", starts=D + 2 * DAY)
    assert [f.status for f in season(listed(0), apart, games=None).fixtures] == ["upcoming"] * 2
    off = Listing(
        source="beta", id="z9", home="BEE", away="ANT", starts=D + DAY, status="cancelled"
    )
    assert season(listed(0), off, games=None).fixture("g0").status == "upcoming"


def test_games_owed_and_not_listed_are_counted_against_each_team():
    held = season(*(listed(i) for i in range(5)))
    audit = held.audit()
    assert audit.short == {"BEE": 1, "CAT": 1} and audit.expected == 6 and not audit.ready
    assert "2 team-games are owed and not listed" in audit.blocks[0]
    assert "BEE: 1 owed and not listed" in str(audit)
    again = listed(0, day=20)
    extra = Listing(source="alpha", id="g9", home="ANT", away="BEE", starts=again.starts)
    audit = season(*(listed(i) for i in range(6)), extra).audit()
    assert audit.over == {"ANT": 1, "BEE": 1} and "more games than they owe" in audit.blocks[0]
    # One called off and one missing: only the missing one is owed.
    off = season(listed(0, status="cancelled"), *(listed(i) for i in range(1, 5))).audit()
    assert off.short == {"BEE": 1, "CAT": 1} and off.statuses == {"upcoming": 4, "canceled": 1}
    # A game that does not count, or belongs to a later stage, is outside the standings.
    cup = Listing(
        source="alpha",
        id="cup",
        home="ANT",
        away="DOG",
        starts=D + 9 * DAY,
        stage="cup",
        counts=False,
    )
    side = Listing(
        source="alpha", id="side", home="ANT", away="DOG", starts=D + 19 * DAY, counts=False
    )
    held = season(*(listed(i) for i in range(6)), cup, side)
    assert held.audit().ready and held.audit().outside == {"cup": 1, "regular": 1}
    assert len(held.remaining) == 6 and held.after("cup")[0].id == "cup"


def test_how_the_schedule_was_known_is_shown():
    whole = [listed(i, basis="archive") for i in range(6)]
    audit = season(*whole).audit()
    assert audit.bases == {"archive": 6} and not audit.prospective and audit.ready
    assert "not known to have been known by then (6 archive)" in str(audit)
    # Settled games no longer depend on when they were scheduled.
    over = [listed(i, basis="archive", status="final", result=Result(1)) for i in range(6)]
    assert season(*over, cutoff=D + 30 * DAY).audit().prospective
    with pytest.raises(ValueError, match="known only after the cutoff"):
        season(listed(0, known_at=D + HOUR))


def test_the_id_moves_with_what_is_said_and_not_with_where_it_was_read():
    whole = [listed(i) for i in range(6)]
    held = season(*whole)
    assert season(*reversed(whole)).id == held.id
    assert freeze(toy(), whole, D, origin={"feeds": ["somewhere"]}).id == held.id
    named = toy(teams=tuple(Team(t, t.title()) for t in TEAMS), sources=("a page",))
    assert freeze(named, whole, D).id == held.id
    assert freeze(toy(), whole, D, rosters={"ANT": ["jo"]}).id != held.id
    assert freeze(toy(version="toy.2"), whole, D).id != held.id
    assert freeze(toy(), whole, D + HOUR).id != held.id
    assert season(listed(0, day=8), *whole[1:]).id != held.id
    assert json.loads(json.dumps(held.to_dict()))["snapshot_id"] == held.id
    with pytest.raises(KeyError, match="no fixture"):
        held.fixture("g7")


def test_a_record_counts_each_result_once_and_a_missing_score_hides_the_totals():
    late = D + 30 * DAY
    games = [
        listed(0, status="final", result=Result.score(100, 90)),
        listed(2, status="final", result=Result.score(80, 81)),
        listed(1, status="final", result=Result(-1)),
        listed(3),
    ]
    table = season(*games, cutoff=late).table()
    assert list(table) == list(TEAMS)
    ant, cat = table["ANT"], table["CAT"]
    assert (ant.won, ant.lost, ant.scored, ant.conceded, ant.margin) == (1, 1, 180, 171, 9)
    assert (cat.won, cat.lost, cat.margin, cat.played) == (1, 1, None, 2)
    assert sum(r.won for r in table.values()) == sum(r.lost for r in table.values()) == 3
    level = season(listed(0, status="final", result=Result(0, 1, 1)), cutoff=late, draws=True)
    assert level.table()["ANT"].drew == 1 and level.table()["BEE"].points((3, 1, 0)) == 1


def test_seasons_refuse_what_they_cannot_hold(desk):
    with pytest.raises(ValueError, match="two fixtures have one ID"):
        Season(toy(), D, (Fixture("g", "regular", "ANT", "BEE", "upcoming"),) * 2)
    with pytest.raises(ValueError, match="a settled fixture has a result"):
        Season(toy(), D, (Fixture("g", "regular", "ANT", "BEE", "settled"),))
    with pytest.raises(ValueError, match="not between two of the teams"):
        Season(toy(), D, (Fixture("g", "regular", "ANT", "EEL", "upcoming"),))
    with pytest.raises(Unsupported, match="no ranking rules"):
        season(listed(0), ranking=None).standings()
    engine = desk.engine()
    with pytest.raises(Unsupported, match="no rules are registered for toy 2026"):
        engine.season("toy", "2026", as_of=D)
    with pytest.raises(Unsupported, match="no rules are registered for other"):
        engine.season("other", as_of=D)
    view = desk.facts.view(SCOPE)
    with pytest.raises(ValueError, match="already registered"):
        engine.register_season(toy(), [Feed(view, "alpha")])
    with pytest.raises(ValueError, match="not this season"):
        engine.register_season(toy(season="2026"), [Feed(view, "alpha")])
    with pytest.raises(ValueError, match="at least one feed"):
        engine.register_season(toy(season="2025"), [])
    old = desk.facts.view(Scope("basketball", "toy", "2026"))
    engine.register_season(toy(season="2026"), [Feed(old, "alpha")])
    with pytest.raises(Ambiguous, match="Name one"):
        engine.season("toy", as_of=D)
    with pytest.raises(ValueError, match="read at a later time"):
        freeze(toy(), [], D, reading=desk.registry.at(D + DAY))
    for wrong in (
        dict(teams=(Team("ANT"),)),
        dict(teams=(Team("ANT"), Team("ANT"))),
        dict(teams=(Team("ANT", groups={"pool": "A"}), Team("BEE"))),
        dict(games=0),
        dict(points=(3, 1)),
    ):
        with pytest.raises(ValueError):
            toy(**wrong)


def test_the_engine_says_what_each_season_can_be_asked(desk):
    from statseye.engine.season import Matrix

    engine = desk.engine()
    (held,) = engine.capabilities()["seasons"]["toy"]
    other = Competition("basketball", "other", "2027", "1", (Team("a"), Team("b")))
    view = desk.facts.view(SCOPE)
    engine.register_season(other, [Feed(view, "alpha")])
    assert set(engine._seasons.capabilities("toy")) == {"toy"}
    assert set(engine.capabilities()["seasons"]) == {"other", "toy"}
    assert held["season"] == "2027" and held["places"] and held["rounds"] == []
    assert held["can"]["simulate"] == "a provider must be passed" and held["provider"] is None
    assert not held["can"]["champion"]
    with pytest.raises(Unsupported, match="pass a provider"):
        engine.season("toy", "2027", as_of=D).simulate(5)
    old = desk.facts.view(Scope("basketball", "toy", "2026"))
    even = Matrix({}, default=0.5)
    engine.register_season(toy(season="2026"), [Feed(old, "alpha")], provider=even)
    one = engine.capabilities()["seasons"]["toy"][0]
    assert (
        one["season"] == "2026" and one["provider"] == "matrix" and one["can"]["simulate"] is True
    )
    assert engine.season("toy", "2026", as_of=D).provider is even


def test_results_are_read_in_each_form_the_sources_store():
    assert read_result({"teams": {"a": {"pts": 3}, "b": {"pts": 1}}}, "a", "b") == Result(1, 3, 1)
    assert read_result({"score": {"a": 1, "b": 2}}, "a", "b") == Result(-1, 1, 2)
    # Level, and settled by kicks.
    shoot = {"score": {"a": 1, "b": 1}, "winner": "b"}
    assert read_result(shoot, "a", "b") == Result(-1, 1, 1)
    assert read_result({"winner": None}, "a", "b") == Result(0)
    assert read_result({"points": {"b": 2, "a": 1}}, "a", "b") == Result(-1, 1, 2)
    # Who won is told and by how much is not, which is another thing than a level score.
    bare = {"score": {"a": None, "b": None}, "winner": "a"}
    assert read_result(bare, "a", "b") == read_result({"winner": "a"}, "a", "b") == Result(1)
    both = {"teams": {"a": {"pts": 3}, "b": {"pts": 1}}, "score": {"a": 3, "b": 1}, "winner": "a"}
    assert read_result(both, "a", "b") == Result(1, 3, 1)
    # Half a score that agrees with the rest, and a winner, is who won and no margin.
    half = {"score": {"a": 100, "b": None}, "teams": {"a": {"pts": 100}, "b": {}}, "winner": "a"}
    assert read_result(half, "a", "b") == Result(1)
    # The halves of two forms make one score together.
    halves = {"score": {"a": 100, "b": None}, "points": {"a": None, "b": 98}}
    assert read_result(halves, "a", "b") == Result(1, 100, 98)
    assert read_result({"score": {"a": 7.0, "b": 0}}, "a", "b") == Result(1, 7, 0)
    with pytest.raises(ValueError, match="needs teams, score or winner"):
        read_result({}, "a", "b")
    with pytest.raises(ValueError, match="side ahead at the end has won"):
        Result(-1, 3, 1)
    with pytest.raises(ValueError, match="both scores or neither"):
        Result(1, 3)


@pytest.mark.parametrize(
    "value, why",
    [
        ({"winner": "c"}, "neither side"),
        ({"score": {"a": 1}}, "other sides"),
        ({"points": {"a": 1, "c": 2}}, "other sides"),
        ({"teams": {"a": {"pts": 1}, "b": {"pts": 2}, "c": {"pts": 3}}}, "other sides"),
        ({"score": {"a": None, "b": None}}, "no score"),
        ({"score": {"a": 1, "b": None}, "winner": None}, "no score"),
        ({"teams": {"a": {}, "b": {}}}, "no score"),
        ({"score": {"a": 1.5, "b": 1}}, "no whole number"),
        ({"score": {"a": "x", "b": 1}}, "is no number"),
        ({"score": {"a": "3", "b": 1}}, "is no number"),
        ({"score": {"a": True, "b": False}}, "is no number"),
        ({"score": {"a": 3, "b": -1}}, "below nothing"),
        ({"score": {"a": -1, "b": None}, "winner": "b"}, "below nothing"),
        ({"score": {"a": float("nan"), "b": 1}}, "no whole number"),
        ({"score": {"a": 100, "b": 98}, "teams": {"a": {"pts": 95}, "b": {"pts": None}}},
         "two different scores"),
        ({"score": {"a": 100, "b": None}, "points": {"a": None, "b": 98}, "winner": "b"},
         "did not score more"),
        ({"score": {"a": float("inf"), "b": 1}}, "no whole number"),
        ({"score": {"a": 1, "b": 2}, "winner": "a"}, "did not score more"),
        ({"score": {"a": 1, "b": 2}, "winner": None}, "did not score more"),
        ({"score": {"a": 1, "b": 2}, "points": {"a": 1, "b": 3}}, "two different scores"),
        ({"teams": {"a": {"pts": 1}, "b": {"pts": 2}}, "score": {"a": 2, "b": 1}}, "two different"),
        ({"teams": ["a", "b"]}, "cannot be read"),
        ({"teams": {"a": 1, "b": 2}}, "cannot be read"),
        ({"score": None}, "cannot be read"),
        ({"score": 5}, "cannot be read"),
    ],
)  # fmt: skip
def test_a_result_that_says_nothing_or_two_things_is_refused(value, why):
    with pytest.raises(ValueError, match=why):
        read_result(value, "a", "b")


def test_the_sides_a_result_names_of_itself():
    assert named({"teams": {"a": {}, "b": {}}}) == named({"points": {"a": 1, "b": 2}}) == ("a", "b")
    for value in ({"winner": "a"}, {"score": 5}, {"teams": ["a", "b"]}, {"score": None}):
        assert named(value) == ()


def test_a_long_audit_is_cut_short_where_it_is_printed_and_nowhere_else():
    held = season(
        cutoff=D, games=None, teams=tuple(Team(f"t{i:02}", f"Team {i}") for i in range(30))
    )
    pairs = [(f"t{i:02}", f"t{j:02}") for i in range(30) for j in range(i)][:40]
    many = [
        Listing(source="alpha", id=f"m{i}", home=a, away=b, starts=D - DAY)
        for i, (a, b) in enumerate(pairs)
    ]
    audit = freeze(held.competition, many, D).audit()
    assert len(audit.to_dict()["unresolved"]) == 40 and "and 30 more like it" in str(audit)
    owing = freeze(toy(teams=held.competition.teams), [], D).audit()
    assert "    Team 0: 3 owed and not listed" in str(owing)


DATA = Path(os.environ.get("STATSEYE_DATA", ".data")) / "nba"
local = pytest.mark.skipif(
    not (DATA / "schedule-2026.parquet").exists(), reason="local NBA archive"
)


@local
@pytest.mark.parametrize("year", range(2022, 2027))
def test_five_real_seasons_come_out_as_the_league_seeded_them(year):
    """The places from the results alone, against who met whom in the postseason, and where.

    The postseason's own games are the check: they were played by the
    official seeds and no place here is read from them.
    """
    from statseye.engine.season.nba import PLAY_IN, PLAYOFFS, archive

    held = archive(DATA, year)
    audit, table = held.audit(), held.standings()
    assert audit.ready and audit.statuses == {"settled": 1230} and table.resolved
    assert {r.played for r in held.table().values()} == {82}
    play_in = held.after(PLAY_IN)
    assert len(play_in) == 6
    for conference in ("East", "West"):
        at = lambda n: table.holder(conference, n)  # noqa: E731, B023
        mine = [f for f in play_in if f.home in held.competition.groups("conference")[conference]]
        met = {frozenset(f.sides): f for f in mine}
        top, low = met[frozenset((at(7), at(8)))], met[frozenset((at(9), at(10)))]
        assert (top.home, low.home) == (at(7), at(9))
        won = lambda f: f.home if f.result.winner > 0 else f.away  # noqa: E731
        lost = lambda f: f.away if f.result.winner > 0 else f.home  # noqa: E731
        last = met[frozenset((lost(top), won(low)))]
        assert last.home == lost(top)
        firsts = {}
        for f in held.after(PLAYOFFS):
            firsts.setdefault(frozenset(f.sides), f)
        for high, other in ((1, won(last)), (2, won(top)), (3, at(6)), (4, at(5))):
            assert firsts[frozenset((at(high), other))].home == at(high)


@local
def test_a_real_season_is_cut_at_a_time_and_says_what_that_leaves():
    from statseye.engine.season.nba import PLAYOFFS, archive

    night, noon = (archive(DATA, 2026, as_of=f"2026-01-15T{h}:00:00Z") for h in ("05", "17"))
    assert night.audit().statuses == {"settled": 595, "in_progress": 7, "upcoming": 628}
    assert noon.audit().statuses == {"settled": 602, "upcoming": 628} and noon.audit().ready
    # The dates come from a file put together later, and it says so.
    assert not noon.audit().prospective and noon.audit().bases == {"archive": 628}
    # Nothing of the postseason was known, and the cup's final counts for nobody.
    assert not noon.after(PLAYOFFS) and noon.audit().outside == {"cup_final": 1}
    assert archive(DATA, 2026).cutoff.year == 2026
