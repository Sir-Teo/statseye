"""State-driven forecasting: the engine reads a game's actions from the ledger itself."""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import GAME, SECOND, STEP, T, edit, game, histories

from statseye import Ledger
from statseye.core import stamp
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
from statseye.engine.conformance import (
    incremental_replay,
    moments_hold,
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

    def __init__(self, mode="recorded"):
        self.mode = mode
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
        return self.register(db, tables())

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
            shown = decision(BASKETBALL_RULES, versions, mark, until=cutoff)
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
        return versions[through].available_at, versions[through].basis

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
