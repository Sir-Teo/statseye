"""State-driven forecasting: the engine reads a game's actions from the ledger itself."""

import os
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import GAME, SECOND, STEP, T, edit, game, histories

from statseye import Ledger
from statseye.core import Fact, stamp
from statseye.engine import (
    BASKETBALL,
    Engine,
    EventKey,
    FinishLive,
    Unsupported,
    away,
    home,
    total,
)
from statseye.engine.adapters import AWAY, HOME
from statseye.engine.audit import CHECKS
from statseye.engine.conformance import (
    incremental_replay,
    moments_hold,
    own_game_hidden,
    reading,
    temporal_invariance,
)
from statseye.engine.grammar import current, decision, reduce, timeline
from statseye.engine.protocols import capabilities
from statseye.engine.rules import BASKETBALL_RULES, FOOTBALL_RULES
from statseye.finish import Finish

MARKS = ("halftime", "end 3Q")
GAP = timedelta(minutes=12)
READ = dict(key="nba", moments=MARKS, questions=[home.score >= 8, total])


def key(name):
    return EventKey("basketball", "nba", "2027", name)


def tables():
    return FinishLive(BASKETBALL, {m: Finish(40, 12, reflect=False) for m in MARKS})


class Shop:
    """Fresh ledgers in one temporary folder, each behind an engine that reads its actions."""

    def __init__(self, mode="recorded", make=tables):
        self.mode = mode
        self.make = make
        self.folder = TemporaryDirectory()
        self.open = []

    def ledger(self):
        db = Ledger(Path(self.folder.name) / f"{len(self.open)}.sqlite")
        self.open.append(db)
        return db

    def register(self, db, live, **how):
        engine = Engine()
        view = db.view(game()[0].fact("feed").scope, mode=self.mode)
        engine.register(
            "nba", BASKETBALL, [live], view=view, source="feed", rules=BASKETBALL_RULES, **how
        )
        return engine

    def build(self, facts):
        db = self.ledger()
        if facts:
            db.append(facts)
        return self.register(db, self.make())

    def __enter__(self):
        return self

    def __exit__(self, *error):
        for db in self.open:
            db.close()
        self.folder.cleanup()


def night():
    """Two finished games and a third, with corrections that arrive during the third."""
    first = game(event=key("a0"), start=T - 2 * GAP)
    second = game(event=key("a1"), start=T - GAP)
    tonight = game()
    half = tonight[8].available_at
    # A correction to the first game's third quarter lands after tonight's halftime.
    fixed = edit(first[10], points=3, revision=2, available_at=half + 2 * STEP)
    # A correction to tonight's own first quarter lands later still.
    own = edit(tonight[2], points=2, revision=2, available_at=half + 3 * STEP)
    return first, second, tonight, fixed, own


def facts(*groups):
    return [a.fact("feed") for group in groups for a in group]


def test_the_engine_reads_state_and_forecasts_from_the_ledger_alone():
    first, second, tonight, fixed, own = night()
    half = tonight[8].available_at
    end = tonight[-1].available_at
    with Shop() as shop:
        engine = shop.build(facts(first, second, tonight, [fixed, own]))
        event = engine.event("nba", "g1")
        assert event.actions(as_of=end) == current(tonight + [own])
        assert event.actions(as_of=half) == tonight[:9]
        state = event.state(as_of=half)
        assert (state.phase, state.period, state.home, state.away) == ("break", 2, 6, 5)
        assert state == reduce(BASKETBALL_RULES, tonight, cutoff=half)
        assert event.state(as_of=T - SECOND).phase == "pregame"
        assert event.state(as_of=end).phase == "final" and event.state(as_of=end).away == 9
        # Nobody supplies a score, a release time or a finished game.
        future = event.forecast(as_of=half + STEP)
        p = future.provenance
        assert (p.checkpoint, p.as_of) == ("halftime", half)
        assert p.inputs == {"elapsed": 1440.0, "home": 6, "away": 5}
        assert p.references["released_games"] == 2
        assert p.references["released_through"] == stamp(second[17].available_at)
        assert p.references["state_basis"] == "recorded"
        assert engine.learned("nba") == {"games": 3, "skipped": {}}
        # The same forecast by name, and at any later time before the third quarter ends.
        assert event.forecast("halftime").forecast_id == future.forecast_id
        assert event.forecast("halftime", at=half).forecast_id == future.forecast_id
        assert event.forecast(as_of=tonight[11].available_at).forecast_id == future.forecast_id
        later = event.forecast(as_of=end)
        assert later.provenance.checkpoint == "end 3Q"
        assert later.provenance.as_of == tonight[12].available_at
        # By then the correction to the first game had arrived, and only then.
        assert later.provenance.references["released_through"] == stamp(fixed.available_at)
        with pytest.raises(Unsupported, match="has not shown g1 reaching halftime"):
            event.forecast("halftime", at=half - SECOND)
        with pytest.raises(Unsupported, match="no nba model forecasts from pregame"):
            event.forecast(as_of=half - SECOND)
        # It equals a forecast assembled by hand from the same actions.
        by_hand = tables()
        for versions in (first + [fixed], second):
            by_hand.learn_game(BASKETBALL_RULES, versions)
        other = Engine()
        other.register("nba", BASKETBALL, [by_hand])
        shown = decision(BASKETBALL_RULES, tonight + [own], "halftime")
        manual = other.event("nba", GAME).forecast("halftime", state=shown.state, at=shown.at)
        for question in (home.score, away.score, total):
            assert future.distribution(question).to_dict() == (
                manual.distribution(question).to_dict()
            )
        # Events are listed in the order their moments were first shown.
        assert [e.event_id for e in engine.events("nba", "halftime", until=end)] == [
            "a1",
            "g1",
        ]
        assert engine.events("nba", "halftime", until=half - SECOND) == [key("a1")]
        assert [e.event_id for e in engine.events("nba", "end 3Q")] == ["a1", "g1"]
        assert engine.events("nba", "halftime", until=half) == [key("a1"), key("g1")]
        # Grading needs no results either: they are derived from the actions.
        card = engine.score("nba", [home.score >= 8, total], as_of="halftime", until=end)
        assert card.outcomes == {"released": 2} and card.pending == 0
        waiting = engine.score("nba", [total], as_of="halftime", until=half + STEP)
        assert waiting.pending == 1 and waiting.outcomes["released"] == 1


def test_the_first_game_of_a_league_waits_for_something_to_learn_from():
    first, second, tonight, fixed, own = night()
    with Shop() as shop:
        engine = shop.build(facts(first, second, tonight))
        # The first game reached halftime before any game had finished.
        assert key("a0") not in engine.events("nba", "halftime")
        with pytest.raises(Unsupported, match="had no released games"):
            engine.event("nba", "a0").forecast("halftime")


def test_corrections_reach_only_the_forecasts_made_after_they_arrived():
    first, second, tonight, fixed, own = night()
    half = tonight[8].available_at
    with Shop() as shop:
        plain = shop.build(facts(first, second, tonight)).event("nba", "g1")
        amended = shop.build(facts(first, second, tonight, [fixed, own])).event("nba", "g1")
        before = plain.forecast("halftime")
        # Neither correction had arrived at halftime, so the forecast is the same one.
        assert amended.forecast("halftime").forecast_id == before.forecast_id
        assert amended.forecast(as_of=own.available_at).forecast_id == before.forecast_id
        # The halftime score the feed first showed stays 6-5 though the play was corrected.
        assert amended.state(as_of=half).away == 5
        assert amended.state(as_of=own.available_at).periods[0] == (3, 2)
        assert amended.forecast("halftime").provenance.inputs["away"] == 5
        # After three quarters the first game's correction is in the table.
        assert amended.forecast("end 3Q").forecast_id != plain.forecast("end 3Q").forecast_id
        assert amended.forecast("end 3Q").expected(home.score) > plain.forecast("end 3Q").expected(
            home.score
        )


def test_a_league_says_what_it_needs_to_read_actions():
    first, second, tonight, fixed, own = night()
    with Shop() as shop:
        db = shop.ledger()
        db.append(facts(first, second, tonight))
        view = db.view(tonight[0].fact("feed").scope)
        engine = Engine()
        with pytest.raises(ValueError, match="event rules need a ledger view"):
            engine.register("nba", BASKETBALL, [tables()], rules=BASKETBALL_RULES)
        with pytest.raises(ValueError, match="expected event rules for basketball"):
            engine.register(
                "nba", BASKETBALL, [tables()], view=view, source="feed", rules=FOOTBALL_RULES
            )
        with pytest.raises(ValueError, match="an action source needs the sport's event rules"):
            engine.register("nba", BASKETBALL, [tables()], view=view, source="feed", actions="x")
        engine.register("nba", BASKETBALL, [tables()], view=view, source="feed")
        with pytest.raises(Unsupported, match="registered without event rules"):
            engine.event("nba", "g1").state()
        with pytest.raises(Unsupported, match="registered without event rules"):
            engine.event("nba", "g1").actions()
        with pytest.raises(Unsupported, match="registered without event rules"):
            engine.learned("nba")
        # A schedule source and an action source may differ.
        split = Engine()
        split.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=view,
            source="league",
            rules=BASKETBALL_RULES,
            actions="feed",
        )
        assert split.event("nba", "g1").forecast("halftime").provenance.inputs["home"] == 6
        silent = Engine()
        silent.register(
            "nba", BASKETBALL, [tables()], view=view, source="league", rules=BASKETBALL_RULES
        )
        assert silent.events("nba", "halftime") == []
        assert silent.event("nba", "g1").state().phase == "pregame"
        # A season the view does not cover is refused, not read as empty.
        with pytest.raises(Unsupported, match="covers nba 2027"):
            split.event("nba", EventKey("basketball", "nba", "2026", "g1")).state()
    assert "actions" in capabilities(tables())


def test_a_game_a_table_cannot_hold_is_reported_and_left_out_whole():
    first, second, tonight, fixed, own = night()
    # A quarter of 45 points is beyond what these tables hold after three quarters.
    wild = game(
        [[], [], [], [("home", 3, 700 - 10 * i) for i in range(15)]],
        event=key("g9"),
        start=T - 3 * GAP,
    )
    with Shop() as shop:
        engine = shop.build(facts(wild, first, second, tonight))
        report = engine.learned("nba")
        assert report["games"] == 3 and list(report["skipped"]) == ["g9"]
        assert "out-of-range" in report["skipped"]["g9"]
        # It was not half learned: the halftime table does not hold it either.
        assert (
            engine.event("nba", "g1").forecast("halftime").provenance.references["released_games"]
            == 2
        )


def test_estimated_times_stay_out_of_a_recorded_view():
    first, second, tonight, fixed, own = night()
    guessed = [[edit(a, basis="estimated") for a in g] for g in (first, second, tonight)]
    with Shop() as shop:
        engine = shop.build(facts(*guessed))
        assert engine.events("nba", "halftime") == []
        assert engine.event("nba", "g1").actions() == []
    with Shop(mode="historical") as shop:
        engine = shop.build(facts(*guessed))
        future = engine.event("nba", "g1").forecast("halftime")
        assert future.provenance.references["state_basis"] == "estimated"
    with Shop() as shop:
        mixed = facts(first, second, [edit(tonight[1], basis="reported"), *tonight[2:]])
        mixed += [tonight[0].fact("feed")]
        engine = Engine()
        db = shop.ledger()
        db.append(mixed)
        view = db.view(tonight[0].fact("feed").scope, mode="historical")
        engine.register(
            "nba", BASKETBALL, [tables()], view=view, source="feed", rules=BASKETBALL_RULES
        )
        future = engine.event("nba", "g1").forecast("halftime")
        assert future.provenance.references["state_basis"] == "reported"


@st.composite
def leagues(draw):
    """Three or four generated games in a row. Their corrections land during later games."""
    count = draw(st.integers(3, 4))
    games = [draw(histories(event=key(f"g{n}"), start=T + n * GAP)) for n in range(count)]
    return games


def cutoffs(draw, games, count=1):
    """Times at or beside an arrival, mostly after the second game reached halftime."""
    times = sorted({a.available_at for g in games for a in g})
    busy = [t for t in times if t >= T + GAP + 8 * STEP]
    return [
        draw(st.sampled_from(draw(st.sampled_from([busy, busy, busy, times]))))
        + draw(st.sampled_from([-1, 0, 1])) * SECOND
        for _ in range(count)
    ]


@given(st.data())
@settings(max_examples=60, deadline=None)
def test_later_actions_never_change_a_reading_taken_from_the_ledger(data):
    games = data.draw(leagues())
    (cutoff,) = cutoffs(data.draw, games)
    with Shop() as shop:
        seen = temporal_invariance(shop.build, facts(*games), cutoff, **READ)
    for mark in MARKS:
        # Agreement alone would pass an engine that never answers. Each game the feed had
        # shown at the moment, once a table had a game to go on, has its forecast.
        expected = {}
        for versions in games:
            shown = decision(BASKETBALL_RULES, versions, mark, until=cutoff, in_play=True)
            taught = [
                entry
                for other in games
                for entry in timeline(BASKETBALL_RULES, other, [mark], until=cutoff)
                if shown is not None and entry[0] <= shown.at
            ]
            # A table is ready while some game's latest figures at that time still stand.
            ready = shown is not None and any(
                (history := timeline(BASKETBALL_RULES, other, [mark], until=shown.at))
                and history[-1][1][mark] is not None
                for other in games
            )
            if ready and taught:
                expected[str(versions[0].event)] = stamp(shown.at)
        issued = {e: row["as_of"] for e, row in seen[mark]["forecasts"].items()}
        assert issued == expected
    for versions in games:
        moments_hold(BASKETBALL_RULES, versions, MARKS, [cutoff, None])


@given(st.data())
@settings(max_examples=20, deadline=None)
def test_an_engine_grown_action_by_action_reads_like_one_rebuilt(data):
    games = data.draw(leagues())
    times = cutoffs(data.draw, games, data.draw(st.integers(2, 4)))
    with Shop() as shop:
        db = shop.ledger()
        live = tables()

        def grow(new):
            if new:
                db.append(new)
            # The same models are taught again from the longer ledger.
            return shop.register(db, live)

        incremental_replay(grow, shop.build, facts(*games), times, **READ)


def test_the_availability_check_catches_a_score_dated_too_early(monkeypatch):
    from statseye.engine import conformance, grammar

    actions = game()
    late = actions[-1].available_at + timedelta(hours=1)
    fixed = [*actions, edit(actions[2], points=2, revision=2, available_at=late)]
    found = moments_hold(BASKETBALL_RULES, fixed, MARKS, [actions[8].available_at, late, None])
    assert found["halftime"].state.away == 5

    def careless(versions, through):
        # Date a score by the action that proved the moment, ignoring corrections under it.
        proof = next(v for v in versions.values() if v.sequence == through)
        return proof.available_at, proof.basis

    monkeypatch.setattr(grammar, "_evidence", careless)
    assert conformance.scoreboard is grammar.scoreboard
    with pytest.raises(AssertionError, match="but the actions bounded then give"):
        moments_hold(BASKETBALL_RULES, fixed, MARKS)


def test_the_checks_catch_a_table_that_dates_a_correction_too_early(monkeypatch):
    from statseye.engine import adapters

    first, second, tonight, fixed, own = night()
    half = tonight[8].available_at
    everything = facts(first, second, tonight, [fixed])
    with Shop() as shop:
        honest = temporal_invariance(shop.build, everything, half, **READ)
        assert honest["halftime"]["forecasts"][str(GAME)]["as_of"] == stamp(half)

        def hasty(rules, actions, marks, **how):
            # Date a game's latest figures from the first time it was learned.
            entries = timeline(rules, actions, marks, **how)
            return entries and [(entries[0][0], entries[-1][1])]

        monkeypatch.setattr(adapters, "timeline", hasty)
        with pytest.raises(AssertionError, match="available after .* changed the reading"):
            temporal_invariance(shop.build, everything, half, **READ)


def test_a_game_never_teaches_its_own_forecast():
    first, second, tonight, fixed, own = night()
    # A source that publishes a whole game at once: halftime arrives with the result.
    at = tonight[-1].available_at
    batch = [edit(a, available_at=at) for a in tonight]
    later = game(event=key("z9"), start=T + GAP)
    assert decision(BASKETBALL_RULES, batch, "halftime").at == at
    assert decision(BASKETBALL_RULES, batch, "halftime", in_play=True) is None
    assert decision(BASKETBALL_RULES, tonight, "halftime", in_play=True) == decision(
        BASKETBALL_RULES, tonight, "halftime"
    )
    with Shop() as shop:
        alone = shop.build(facts(batch))
        assert alone.learned("nba") == {"games": 1, "skipped": {}}
        assert alone.events("nba", "halftime") == [] and alone.events("nba", "end 3Q") == []
        with pytest.raises(Unsupported, match="together with its result"):
            alone.event("nba", "g1").forecast("halftime")
        with pytest.raises(Unsupported, match="no nba model forecasts from pregame"):
            alone.event("nba", "g1").forecast(as_of=at + STEP)
        assert not alone.score("nba", [total], as_of="halftime").outcomes
        everything = facts(first, second, batch, later)
        engine = shop.build(everything)
        # The batch game is no decision of its own, and still teaches the game after it.
        assert [e.event_id for e in engine.events("nba", "halftime")] == ["a1", "z9"]
        assert (
            engine.event("nba", "z9").forecast("halftime").provenance.references["released_games"]
            == 3
        )
        own_game_hidden(
            shop.build, everything, later[-1].available_at, rules=BASKETBALL_RULES, **READ
        )
    # The model keeps the rule by itself, whoever supplies the score and whenever.
    live = tables()
    live.learn_game(BASKETBALL_RULES, tonight)
    other = Engine()
    other.register("nba", BASKETBALL, [live])
    state = decision(BASKETBALL_RULES, tonight, "halftime").state
    for name in (GAME, "g1"):
        with pytest.raises(Unsupported, match="had no released games"):
            other.event("nba", name).forecast("halftime", state=state, at=at + GAP)
    live.learn_game(BASKETBALL_RULES, first)
    mine = other.event("nba", GAME).forecast("halftime", state=state, at=at + GAP)
    assert mine.provenance.references["released_games"] == 1
    theirs = other.event("nba", key("z9")).forecast("halftime", state=state, at=at + GAP)
    assert theirs.provenance.references["released_games"] == 2
    assert mine.forecast_id != theirs.forecast_id


def edge(start):
    """A game whose home side scores exactly 40 in the fourth quarter, the most a table holds."""
    fourth = [("home", 3, 700 - 10 * i) for i in range(13)] + [("home", 1, 100)]
    return game(
        [[("home", 2, 700)], [("away", 2, 500)], [("away", 2, 600)], fourth],
        event=key("a0"),
        start=start,
    )


def roomy():
    """The halftime table has room for a correction the three-quarter table cannot hold."""
    return FinishLive(
        BASKETBALL,
        {"halftime": Finish(60, 12, reflect=False), "end 3Q": Finish(40, 12, reflect=False)},
    )


def test_a_correction_a_table_cannot_hold_leaves_earlier_learning_in_place():
    first, second, tonight, fixed, own = night()
    wide = edge(T - 2 * GAP)
    after = tonight[-1].available_at + STEP
    # A later correction takes the fourth quarter to 41, beyond the three-quarter table.
    push = edit(wide[-3], points=2, revision=2, available_at=after)
    back = edit(wide[-3], points=1, revision=3, available_at=after + STEP)
    late = game(event=key("z9"), start=T + GAP)
    with Shop(make=roomy) as shop:
        before = shop.build(facts(wide, second, tonight))
        amended = shop.build(facts(wide, second, tonight, [push], late))
        assert before.learned("nba") == {"games": 3, "skipped": {}}
        report = amended.learned("nba")
        assert report["games"] == 3 and list(report["skipped"]) == ["a0"]
        assert "out-of-range" in report["skipped"]["a0"]
        assert stamp(after) in report["skipped"]["a0"]
        for mark in MARKS:
            issued = before.event("nba", "g1").forecast(mark)
            again = amended.event("nba", "g1").forecast(mark)
            assert again.forecast_id == issued.forecast_id
            assert again.provenance.references["released_games"] == 2
            # From the correction on the game is gone from both tables, though the
            # halftime table could have held it: a release is taken whole.
            assert (
                amended.event("nba", "z9").forecast(mark).provenance.references["released_games"]
                == 2
            )
        everything = facts(wide, second, tonight, [push], late)
        temporal_invariance(shop.build, everything, tonight[-1].available_at, **READ)
        # A correction back into range is learned again, from its own time.
        mended = shop.build(facts(wide, second, tonight, [push, back], late))
        assert mended.learned("nba") == {"games": 4, "skipped": {}}
        assert (
            mended.event("nba", "z9").forecast("halftime").provenance.references["released_games"]
            == 3
        )
    # Learning by hand says the same, and saying it twice changes nothing.
    live = roomy()
    assert live.learn_game(BASKETBALL_RULES, wide) == list(MARKS)
    for _ in range(2):
        with pytest.raises(ValueError, match="from the correction received .* Earlier figures"):
            live.learn_game(BASKETBALL_RULES, [*wide, push])
    half, three = (BASKETBALL.checkpoint(m) for m in MARKS)
    assert live.ready(half, after - SECOND) and not live.ready(half, after)
    assert live.learn_game(BASKETBALL_RULES, [*wide, push, back]) == list(MARKS)
    assert live.ready(three, after + STEP) and not live.ready(three, after)
    # A game never in range leaves no trace, as before.
    fresh = roomy()
    with pytest.raises(ValueError, match="out-of-range scoring changes$"):
        fresh.learn_game(BASKETBALL_RULES, [*wide[:-3], edit(wide[-3], points=2), *wide[-2:]])
    assert not fresh.ready(BASKETBALL.checkpoint("halftime"), after + GAP)


def tight(limit=5):
    """Tables small enough that generated games are often beyond them."""
    return FinishLive(BASKETBALL, {m: Finish(limit, 12, reflect=False) for m in MARKS})


@given(st.data())
@settings(max_examples=40, deadline=None)
def test_refused_corrections_and_own_results_never_reach_an_earlier_reading(data):
    games = data.draw(leagues())
    for n in range(len(games)):
        if data.draw(st.integers(0, 2)) == 0:
            # A source that publishes a whole game at once.
            at = max(a.available_at for a in games[n])
            games[n] = [edit(a, available_at=at) for a in games[n]]
    limit = data.draw(st.sampled_from([4, 6, 9]))
    times = cutoffs(data.draw, games, 3)
    end = max(a.available_at for g in games for a in g)
    with Shop(make=lambda: tight(limit)) as shop:
        for cutoff in times:
            temporal_invariance(shop.build, facts(*games), cutoff, **READ)
        own_game_hidden(shop.build, facts(*games), end, rules=BASKETBALL_RULES, **READ)
        db = shop.ledger()
        live = tight(limit)

        def grow(new):
            if new:
                db.append(new)
            return shop.register(db, live)

        incremental_replay(grow, shop.build, facts(*games), times, **READ)


def test_the_checks_catch_a_game_that_teaches_its_own_forecast(monkeypatch):
    from statseye.engine import adapters, grammar

    first, second, tonight, fixed, own = night()
    at = tonight[-1].available_at
    batch = [edit(a, available_at=at) for a in tonight]
    everything = facts(first, second, batch)
    with Shop() as shop:
        own_game_hidden(shop.build, everything, at, rules=BASKETBALL_RULES, **READ)
        # List a moment shown with the result, and let the table keep the game itself.
        monkeypatch.setattr(grammar, "_over", lambda rules, versions: False)
        monkeypatch.setattr(adapters, "_is", lambda held, event: False)
        with pytest.raises(AssertionError, match="changes when its own later play is hidden"):
            own_game_hidden(shop.build, everything, at, rules=BASKETBALL_RULES, **READ)
        # Either rule alone is enough: the table's own is the second line of defence.
        monkeypatch.undo()
        monkeypatch.setattr(adapters, "_is", lambda held, event: False)
        own_game_hidden(shop.build, everything, at, rules=BASKETBALL_RULES, **READ)
        monkeypatch.undo()
        monkeypatch.setattr(grammar, "_over", lambda rules, versions: False)
        own_game_hidden(shop.build, everything, at, rules=BASKETBALL_RULES, **READ)


def test_the_checks_catch_a_refused_correction_that_erases_earlier_learning(monkeypatch):
    first, second, tonight, fixed, own = night()
    wide = edge(T - 2 * GAP)
    push = edit(wide[-3], points=2, revision=2, available_at=tonight[-1].available_at + STEP)
    everything = facts(wide, second, tonight, [push])
    half = tonight[8].available_at
    honest = FinishLive.learn_game

    def all_or_nothing(self, rules, actions, **how):
        # Refuse the whole game when any release is refused, as an earlier version did.
        actions = list(actions)
        honest(roomy(), rules, actions, **how)
        return honest(self, rules, actions, **how)

    with Shop(make=roomy) as shop:
        seen = temporal_invariance(shop.build, everything, half, **READ)
        assert seen["halftime"]["forecasts"][str(GAME)]["as_of"] == stamp(half)
        monkeypatch.setattr(FinishLive, "learn_game", all_or_nothing)
        with pytest.raises(AssertionError, match="available after .* changed the reading"):
            temporal_invariance(shop.build, everything, half, **READ)


def test_an_audit_says_what_the_stored_actions_can_support():
    first, second, tonight, fixed, own = night()
    at = tonight[-1].available_at
    batch = [edit(a, available_at=at) for a in game(event=key("b1"))]
    cut = game(event=key("c1"), start=T - 4 * GAP)[:14]
    # A score arrives after its own quarter closed, and a second tip-off breaks the rules.
    slow = game(event=key("s1"), start=T - 5 * GAP)
    slow[2] = edit(slow[2], available_at=slow[6].available_at)
    twice = game(event=key("t1"), start=T - 6 * GAP)
    twice.insert(3, edit(twice[0], sequence=35, available_at=twice[3].available_at))
    wild = game(
        [[], [], [], [("home", 3, 700 - 10 * i) for i in range(15)]],
        event=key("w1"),
        start=T - 3 * GAP,
    )
    stored = facts(first, second, tonight, [fixed, own], batch, cut, slow, twice, wild)
    # References: a0 before its correction, b1 simply wrong, x0 not a stored game.
    finals = {"a0": (11, 10), "a1": (11, 10), "g1": (11, 9), "b1": (11, 12), "x0": (1, 1)}
    periods = {"a1": [(3, 3), (3, 2), (2, 2), (3, 3)], "g1": [(3, 3), (3, 2), (2, 2), (3, 3)]}
    with Shop() as shop:
        db = shop.ledger()
        db.append(stored)
        engine = shop.register(db, tables(), exclude=["a1"])
        report = engine.audit("nba", finals=finals, periods=periods)
        assert (report.games, report.actions, report.learned) == (8, len(stored), 4)
        assert report.bases == {"recorded": len(stored)}
        assert report.checks == tuple(CHECKS)
        assert report.findings == {
            "illegal": {
                "t1": "1 action(s), first period_start at sequence 35: period 1 has not ended"
            },
            "unfinished": {"c1": "stops in period 4, live"},
            "score": {
                "a0": "derived 12-10, reference 11-10",
                "b1": "derived 11-10, reference 11-12",
            },
            "periods": {"g1": "period 1: derived 3-2, reference 3-3"},
            "late": {"s1": "1 score(s)"},
            "order": {"s1": "3 action(s)"},
            "hindsight": {"b1": "halftime, end 3Q"},
            "refused": {"w1": "mismatched or out-of-range scoring changes"},
            "excluded": {"a1": "left out at registration"},
        }
        assert report.summary()["score"] == 2 and report.event("b1").keys() == {
            "score",
            "hindsight",
        }
        assert report.flagged("score", "illegal") == ["a0", "b1", "t1"]
        assert len(report.flagged()) == 8 and "g1" in report.flagged()
        assert report.to_dict()["checks"]["late"] == CHECKS["late"]
        assert str(report).startswith("nba: 8 games, 155 action versions, 4 learned, 8 flagged")
        with pytest.raises(ValueError, match="unknown check"):
            report.flagged("scores")
        # An excluded game is read on request and otherwise left alone.
        assert key("a1") not in engine.events("nba", "halftime")
        assert engine.event("nba", "a1").state().phase == "final"
        with pytest.raises(Unsupported, match="a1 is excluded from the nba actions"):
            engine.event("nba", "a1").forecast("halftime")
        assert (
            engine.event("nba", "g1").forecast("halftime").provenance.references["released_games"]
            == 2
        )
        # Bounded earlier, the audit sees only what had arrived. Without references the
        # score checks do not run.
        early = engine.audit("nba", until=T - SECOND)
        assert early.checks == tuple(c for c in CHECKS if c not in ("score", "periods"))
        assert early.games == 6 and "g1" not in early.flagged()
        # Leaving out what the audit flagged gives the league without those games.
        clean = shop.register(db, tables(), exclude=report.flagged("score", "illegal", "refused"))
        assert clean.learned("nba") == {"games": 3, "skipped": {}}
        assert clean.audit("nba").summary()["excluded"] == 4
        with pytest.raises(ValueError, match="an action source needs the sport's event rules"):
            Engine().register("nba", BASKETBALL, [tables()], exclude=["a1"])
    plain = Engine()
    plain.register("nba", BASKETBALL, [tables()])
    with pytest.raises(Unsupported, match="registered without event rules"):
        plain.audit("nba")


class Results:
    """An adapter that forecasts nothing and holds results: some, none, or not its business."""

    name, interface, interventions = "results", 1, frozenset()

    def __init__(self, held=None):
        self.held = held

    def supports(self, checkpoint):
        return False

    def forecast(self, event, *, checkpoint, known, state, scenario, at):
        raise Unsupported("results only")

    def outcome(self, event, at=None):
        if self.held is None:
            raise Unsupported(f"no record of {event}")
        return self.held.get(event)


def test_an_adapter_without_a_result_leaves_grading_to_the_actions():
    first, second, tonight, fixed, own = night()
    end = tonight[-1].available_at
    stored = facts(first, second, tonight, [fixed, own])
    ask = [home.score >= 8, total]
    with Shop() as shop:
        db = shop.ledger()
        db.append(stored)
        alone = shop.register(db, tables())
        card = alone.score("nba", ask, as_of="halftime", until=end)
        assert card.outcomes == {"released": 2} and card.pending == 0
        cover = alone.coverage("nba", until=end)
        assert cover.moments["halftime"]["graded"] == 2
        # A second model whose results are pending, or that does not know these games,
        # changes nothing, whichever is registered first.
        for others in ([Results({})], [Results()], [Results(), Results({})]):
            for order in (lambda live, more: [live, *more], lambda live, more: [*more, live]):
                mixed = Engine()
                view = db.view(tonight[0].fact("feed").scope)
                mixed.register(
                    "nba",
                    BASKETBALL,
                    order(tables(), others),
                    view=view,
                    source="feed",
                    rules=BASKETBALL_RULES,
                )
                again = mixed.score("nba", ask, as_of="halftime", until=end)
                assert again.summary() == card.summary()
                assert mixed.coverage("nba", until=end) == cover
                assert reading(mixed, "nba", end, moments=MARKS, questions=ask) == reading(
                    alone, "nba", end, moments=MARKS, questions=ask
                )
        # A result an adapter does hold comes first.
        official = Engine()
        official.register(
            "nba",
            BASKETBALL,
            [tables(), Results({GAME: {HOME: 30, AWAY: 0}})],
            view=db.view(tonight[0].fact("feed").scope),
            source="feed",
            rules=BASKETBALL_RULES,
        )
        theirs = official.score("nba", ask, as_of="halftime", until=end)
        assert theirs.outcomes == {"released": 2} and theirs.summary() != card.summary()


def unreadable(name, at, subject="00000001", **value):
    """A stored action no version of the grammar can read."""
    scope = game()[0].fact("feed").scope
    return Fact(
        scope=scope,
        event_id=name,
        source="feed",
        kind="action",
        subject=subject,
        revision=1,
        basis="recorded",
        value={"kind": "bogus", "period": 1, **value},
        received_at=at,
    )


def test_an_action_that_cannot_be_read_stops_only_its_own_event_from_its_arrival():
    first, second, tonight, fixed, own = night()
    half, end = tonight[8].available_at, tonight[-1].available_at
    stored = facts(first, second, tonight)
    ask = [home.score >= 8, total]
    # One for a game nobody stored, one in the middle of tonight's third quarter.
    stray = unreadable("zz", end + GAP)
    glitch = unreadable("g1", tonight[10].available_at, subject="next", period="three")
    with Shop() as shop:
        clean = shop.build(stored)
        for bad in (stray, glitch):
            broken = shop.build([*stored, bad])
            at = bad.available_at
            # Every other game reads as before, at any time.
            for name, versions in (("a0", first), ("a1", second)):
                for when in (versions[-1].available_at, end + 2 * GAP):
                    assert broken.event("nba", name).state(as_of=when) == (
                        clean.event("nba", name).state(as_of=when)
                    )
            # So does everything bounded before it arrived.
            before = at - SECOND
            assert reading(broken, "nba", before, moments=MARKS, questions=ask) == reading(
                clean, "nba", before, moments=MARKS, questions=ask
            )
            assert broken.history("nba", until=before).games == (
                clean.history("nba", until=before).games
            )
            assert broken.coverage("nba", until=before) == clean.coverage("nba", until=before)
            temporal_invariance(shop.build, [*stored, bad], before, **READ)
            # The audit names it, and only from the time it arrived.
            report = broken.audit("nba")
            assert report.summary()["unread"] == 1 and report.flagged("unread") == [bad.event_id]
            assert "unknown kind" in report.findings["unread"][bad.event_id] or (
                "unexpected keyword" in report.findings["unread"][bad.event_id]
                or "neither a key nor a sequence number" in report.findings["unread"][bad.event_id]
            )
            assert stamp(at) in report.findings["unread"][bad.event_id]
            assert "unread" not in broken.audit("nba", until=before).findings
        # A game nobody stored is no game: nothing else differs at all.
        lost = shop.build([*stored, stray])
        assert reading(lost, "nba", end + 2 * GAP, moments=MARKS, questions=ask) == reading(
            clean, "nba", end + 2 * GAP, moments=MARKS, questions=ask
        )
        assert lost.history("nba").games == clean.history("nba").games
        assert lost.learned("nba") == clean.learned("nba")
        with pytest.raises(ValueError, match="zz has a stored action the engine cannot read"):
            lost.event("nba", "zz").state()
        assert lost.event("nba", "zz").state(as_of=end).phase == "pregame"
        # Tonight's game is read up to the glitch and never past it.
        cut = shop.build([*stored, glitch])
        event = cut.event("nba", "g1")
        assert event.state(as_of=half) == clean.event("nba", "g1").state(as_of=half)
        assert event.forecast("halftime").forecast_id == (
            clean.event("nba", "g1").forecast("halftime").forecast_id
        )
        for when in (glitch.available_at, end):
            with pytest.raises(ValueError, match="read only before then"):
                event.state(as_of=when)
            with pytest.raises(ValueError, match="read only before then"):
                event.actions(as_of=when)
        # It never reached three quarters or its end, so it is not learned, listed or graded.
        assert cut.learned("nba") == {"games": 2, "skipped": {}}
        assert key("g1") not in cut.events("nba", "end 3Q")
        card = cut.score("nba", ask, as_of="halftime", until=end)
        assert card.outcomes == {"released": 1} and card.pending == 1
        assert cut.history("nba").unfinished == (GAME,)
        # It is the league with that game's later actions never stored.
        same = shop.build([f for f in stored if f.event_id != "g1" or f.available_at < at])
        assert reading(cut, "nba", end, moments=MARKS, questions=ask) == reading(
            same, "nba", end, moments=MARKS, questions=ask
        )


@given(st.data())
@settings(max_examples=30, deadline=None)
def test_an_unreadable_action_never_reaches_another_event_or_an_earlier_reading(data):
    games = data.draw(leagues())
    stored = facts(*games)
    times = sorted({a.available_at for g in games for a in g})
    at = data.draw(st.sampled_from(times))
    names = [g[0].event.event_id for g in games]
    name = data.draw(st.sampled_from([*names, "zz"]))
    bad = unreadable(name, at)
    marks = cutoffs(data.draw, games, 2)
    with Shop() as shop:
        for cutoff in marks:
            temporal_invariance(shop.build, [*stored, bad], cutoff, **READ)
        broken, clean = shop.build([*stored, bad]), shop.build(stored)
        # The event is read as if nothing of it had been stored from that instant on.
        same = shop.build([f for f in stored if f.event_id != name or f.available_at < at])
        for cutoff in [*marks, times[-1]]:
            assert reading(
                broken, "nba", cutoff, **{k: v for k, v in READ.items() if k != "key"}
            ) == (reading(same, "nba", cutoff, **{k: v for k, v in READ.items() if k != "key"}))
            whole, kept = broken.history("nba", until=cutoff), same.history("nba", until=cutoff)
            assert (whole.games, whole.unfinished) == (kept.games, kept.unfinished)
            assert broken.coverage("nba", until=cutoff) == same.coverage("nba", until=cutoff)
            for other in names:
                event = broken.event("nba", other)
                if other == name and cutoff >= at:
                    with pytest.raises(ValueError, match="cannot read"):
                        event.state(as_of=cutoff)
                else:
                    assert event.state(as_of=cutoff) == (
                        clean.event("nba", other).state(as_of=cutoff)
                    )
        assert broken.audit("nba", until=times[-1]).flagged("unread") == [name]


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_archived_nba_games_forecast_from_a_ledger_of_actions(monkeypatch):
    from research.intermission.archive import summaries
    from statseye import Scope
    from statseye.engine.translate import espn_basketball

    monkeypatch.chdir(ROOT)
    games = {}
    for n, (event, _, body) in enumerate(summaries("")):
        if n == 36:
            break
        games[event] = espn_basketball(body, EventKey("basketball", "nba", "2027", event))
    stored = [a.fact("espn") for actions in games.values() for a in actions]

    def live():
        return FinishLive(BASKETBALL, {"halftime": Finish(110, 30)}, tie_break=0.5)

    with Shop(mode="historical") as shop:

        def build(some):
            db = shop.ledger()
            db.append(some)
            engine = Engine()
            view = db.view(Scope("basketball", "nba", "2027"), mode="historical")
            engine.register(
                "nba", BASKETBALL, [live()], view=view, source="espn", rules=BASKETBALL_RULES
            )
            return engine

        engine = build(stored)
        assert engine.learned("nba") == {"games": 36, "skipped": {}}
        listed = engine.events("nba", "halftime")
        # Every game but the first to reach halftime had a finished game to learn from.
        shown = {e: decision(BASKETBALL_RULES, a, "halftime") for e, a in games.items()}
        earliest = min(shown, key=lambda e: shown[e].at)
        assert len(listed) == 35 and earliest not in {e.event_id for e in listed}
        by_hand = live()
        for actions in games.values():
            by_hand.learn_game(BASKETBALL_RULES, actions)
        other = Engine()
        other.register("nba", BASKETBALL, [by_hand])
        for event in listed:
            future = engine.event("nba", event).forecast("halftime")
            first = shown[event.event_id]
            p = future.provenance
            assert (p.as_of, p.inputs["home"], p.inputs["away"]) == (
                first.at,
                first.state.home,
                first.state.away,
            )
            assert p.references["state_basis"] == "estimated"
            manual = other.event("nba", event).forecast("halftime", state=first.state, at=first.at)
            assert future.probability(home.wins()) == manual.probability(home.wins())
            assert future.distribution(total).to_dict() == manual.distribution(total).to_dict()
        card = engine.score("nba", [home.wins(), total], as_of="halftime")
        assert card.outcomes == {"released": 35} and card.pending == 0
        # Cut the ledger in the middle of the archive: what was read by then does not change.
        middle = sorted(m.at for m in shown.values())[18] + timedelta(minutes=20)
        seen = temporal_invariance(
            build, stored, middle, key="nba", moments=("halftime",), questions=[home.wins()]
        )
        reached = sum(m.at <= middle for m in shown.values())
        assert len(seen["halftime"]["forecasts"]) == reached - 1 >= 18


@pytest.mark.skipif(
    os.environ.get("STATSEYE_FULL_ARCHIVE") != "1"
    or not (ROOT / ".data" / "realtime" / "plays").is_dir(),
    reason="set STATSEYE_FULL_ARCHIVE=1 with the local NBA play archive",
)
def test_the_whole_nba_archive_is_audited_and_forecast_from_one_ledger(monkeypatch):
    from research.intermission.archive import summaries
    from statseye import Scope
    from statseye.engine.translate import espn_basketball

    monkeypatch.chdir(ROOT)
    finals, lines, stored = {}, {}, []
    for prefix in ("previous_", ""):
        for event, _, body in summaries(prefix):
            sides = {t["homeAway"]: t for t in body["header"]["competitions"][0]["competitors"]}
            finals[event] = (int(sides["home"]["score"]), int(sides["away"]["score"]))
            by_period = [
                [int(float(v["displayValue"])) for v in sides[s]["linescores"]]
                for s in ("home", "away")
            ]
            lines[event] = list(zip(*by_period, strict=True))
            actions = espn_basketball(body, EventKey("basketball", "nba", "all", event))
            stored += [a.fact("espn") for a in actions]
    assert len(finals) >= 1584 and len(stored) >= 778_757
    with Shop(mode="historical") as shop:
        db = shop.ledger()
        db.append(stored)
        view = db.view(Scope("basketball", "nba", "all"), mode="historical")

        def register(**how):
            engine = Engine()
            live = FinishLive(BASKETBALL, {"halftime": Finish(110, 30)}, tie_break=0.5)
            engine.register(
                "nba", BASKETBALL, [live], view=view, source="espn", rules=BASKETBALL_RULES, **how
            )
            return engine

        engine = register()
        report = engine.audit("nba", finals=finals, periods=lines)
        # The five games known not to rebuild are found by the audit, not by a list.
        from test_engine_grammar import GAPS

        assert set(report.findings["score"]) == set(report.findings["periods"]) == GAPS
        assert report.findings["unfinished"] == {"0022500614": "stops in period 4, live"}
        assert not report.findings.get("illegal") and not report.findings.get("refused")
        # Two games were published whole: halftime first appeared with the result.
        hindsight = {"0022500127": "halftime", "0022600101": "halftime"}
        assert {e: report.findings["hindsight"].get(e) for e in hindsight} == hindsight
        assert report.bases == {"estimated": len(stored)}
        assert report.learned == len(finals) - 1
        listed = {e.event_id for e in engine.events("nba", "halftime")}
        assert not listed & set(report.findings["hindsight"])
        # Every game but the first to finish a half, and those shown only in hindsight.
        assert len(listed) == len(finals) - 1 - len(report.findings["hindsight"])
        # Without the doubtful games, no model learns a score that is known to be wrong.
        doubtful = report.flagged("illegal", "unfinished", "score", "periods")
        clean = register(exclude=doubtful)
        assert clean.learned("nba") == {"games": len(finals) - len(GAPS), "skipped": {}}
        again = clean.audit("nba", finals=finals, periods=lines)
        assert set(again.findings["excluded"]) == GAPS == set(again.findings["score"])
        card = clean.score("nba", [home.wins(), total], as_of="halftime")
        assert card.pending == 0
        assert card.outcomes == {
            "released": len(finals) - len(GAPS) - 1 - len(report.findings["hindsight"])
        }
        # Coverage counts the same games without forecasting any of them.
        cover = clean.coverage("nba")
        kept = len(finals) - len(GAPS)
        assert (cover.games, cover.finished, cover.excluded) == (len(finals), len(finals) - 1, 5)
        assert cover.moments == {
            "halftime": {
                "reached": kept,
                "hindsight": 2,
                "forecast": kept - 3,
                "graded": kept - 3,
                "pending": 0,
            }
        }
        past = clean.history("nba")
        assert len(past) == kept and not past.unfinished and past.totals()["overtime"] == 69
