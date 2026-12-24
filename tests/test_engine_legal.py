"""Legal outcomes: what the rules allow as a final score, whatever a model says is likely."""

from dataclasses import replace
from datetime import UTC, datetime
from itertools import product

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Ledger
from statseye.core import Scope
from statseye.engine import (
    AWAY,
    BASKETBALL,
    HOME,
    INTERFACE,
    RESULT,
    SOCCER,
    TENNIS,
    TENNIS_FIVE,
    Block,
    Branch,
    Engine,
    EventKey,
    FinishLive,
    Future,
    GameState,
    Provenance,
    Unsupported,
    away,
    home,
    player,
)
from statseye.engine.adapters import final_rule, lawful
from statseye.engine.grammar import SportRules, timed_final
from statseye.engine.rules import (
    BASKETBALL_RULES,
    FOOTBALL_RULES,
    TENNIS_RULES,
    FirstTo,
    default_rules,
    tennis,
)
from statseye.finish import Finish

T = datetime(2026, 11, 1, 23, tzinfo=UTC)
GAME = EventKey("basketball", "nba", "2027", "g1")
MATCH = EventKey("tennis", "atp", "2027", "m1")
POINTS = ("player", "p1", "pts")


def told(event, horizon="final", adapter="careless"):
    return Provenance(*event, "H", "A", T, "pregame", horizon, adapter, ((adapter, "1"),))


def scores(rows, *, exact=True, extra=None):
    """A block of final scores: ``rows`` are (home, away, weight)."""
    home_, away_, weight = map(np.array, zip(*rows, strict=True))
    columns = {HOME: home_, AWAY: away_, RESULT: np.sign(home_ - away_)}
    return Block({**columns, **(extra or {})}, weight / weight.sum(), "careless score", exact)


class Careless:
    """A model that answers with whatever it was given, possible or not."""

    name = "careless"
    interface = INTERFACE
    interventions = frozenset()

    def __init__(self, sport, moment, future):
        self.moment = sport.checkpoint(moment)
        self.future = future

    def supports(self, checkpoint):
        return checkpoint == self.moment

    def events(self):
        return [self.future.provenance.event]

    def decision(self, event, at=None):
        return T

    def forecast(self, event, *, checkpoint, known, state, scenario, at):
        return self.future

    def simulate(self, event, *, checkpoint, known, state, scenario, at, draws, seed):
        return self.future


def asked(sport, future, moment="pregame", key="league", **how):
    engine = Engine()
    engine.register(key, sport, [Careless(sport, moment, future)])
    return engine.event(key, future.provenance.event_id)


def mass(future):
    """Every final score a forecast holds with some probability."""
    found = {}
    for branch in future.branches:
        for block in branch.blocks:
            if HOME in block.columns and AWAY in block.columns:
                pairs = zip(block.columns[HOME], block.columns[AWAY], block.weights, strict=True)
                for h, a, w in pairs:
                    if w > 0:
                        found[int(h), int(a)] = found.get((int(h), int(a)), 0) + branch.weight * w
    return found


def test_rules_say_which_final_scores_can_happen():
    for rules in (BASKETBALL_RULES, FOOTBALL_RULES, TENNIS_RULES, tennis(5)):
        assert isinstance(rules, SportRules)
    at = GameState(1440.0, 50, 48)
    nba = BASKETBALL_RULES.valid_final
    # A score never falls. Basketball has no draw, but regulation may end level.
    assert nba(at, 101, 99) and nba(at, 50, 48) and nba(None, 0, 1)
    assert not nba(at, 49, 60) and not nba(at, 60, 47) and not nba(None, -1, 3)
    assert not nba(at, 100, 100) and nba(at, 100, 100, regulation=True)
    assert not nba(None, 0, 0) and nba(None, 0, 0, regulation=True)
    # Football and soccer may end level, with or without event rules to say so.
    assert FOOTBALL_RULES.valid_final(at, 50, 50) and not FOOTBALL_RULES.valid_final(at, 49, 50)
    soccer = final_rule(SOCCER).valid_final
    assert soccer(GameState(2700.0, 1, 0), 1, 1) and not soccer(GameState(2700.0, 1, 0), 0, 1)
    assert timed_final(SOCCER, None, 0, 0) and not timed_final(BASKETBALL, None, 0, 0)
    # Without a clock only the event rules know, and without them nothing is checked.
    # Without rules of its own a competition gets the sport's, of its own length.
    assert final_rule(TENNIS) is TENNIS_RULES and final_rule(TENNIS, tennis(5)).sets == 3
    assert final_rule(TENNIS_FIVE).sets == 3 and final_rule(TENNIS).sets == 2
    curling = replace(TENNIS, key="curling")
    assert default_rules(curling) is None and not hasattr(final_rule(curling), "valid_final")
    assert default_rules(BASKETBALL) is BASKETBALL_RULES
    # A league match has the sport's own rules. One that must have a winner has none
    # until its competition says whether extra time comes before the kicks.
    assert default_rules(SOCCER).sport is SOCCER and not default_rules(SOCCER).shootout
    assert default_rules(replace(SOCCER, draws=False)) is None
    three, five = TENNIS_RULES.valid_final, tennis(5).valid_final
    start = None
    assert {s for s in product(range(5), repeat=2) if three(start, *s)} == {
        (2, 0),
        (2, 1),
        (0, 2),
        (1, 2),
    }
    assert {s for s in product(range(5), repeat=2) if five(start, *s)} == {
        (3, 0),
        (3, 1),
        (3, 2),
        (0, 3),
        (1, 3),
        (2, 3),
    }
    down = GameState(1.0, 0, 1)
    assert {s for s in product(range(4), repeat=2) if three(down, *s)} == {(0, 2), (1, 2), (2, 1)}
    over = GameState(2.0, 2, 0)
    assert {s for s in product(range(4), repeat=2) if three(over, *s)} == {(2, 0)}


def test_first_to_a_number_allows_what_play_can_reach():
    snooker = replace(TENNIS, key="snooker", unit="frames", periods=(1,) * 7)
    rules, start = FirstTo(snooker, 4), None
    legal = {s for s in product(range(7), repeat=2) if rules.valid_final(start, *s)}
    assert legal == {(4, n) for n in range(4)} | {(n, 4) for n in range(4)}
    assert not rules.valid_final(start, 4, 1.5)
    # From three frames to two it goes on from there, and what is won stays won.
    at, over = GameState(5.0, 3, 2), GameState(6.0, 4, 2)
    assert {s for s in product(range(7), repeat=2) if rules.valid_final(at, *s)} == {
        (4, 2),
        (4, 3),
        (3, 4),
    }
    assert rules.valid_final(over, 4, 2) and not rules.valid_final(over, 4, 3)
    assert rules.valid_result(at, -1) and not rules.valid_result(over, -1)
    assert rules.valid_result(start, 1, 4, 3) and not rules.valid_result(start, -1, 4, 3)
    assert not rules.valid_result(start, 0)
    assert final_rule(snooker, rules) is rules
    with pytest.raises(ValueError, match="clock or draws"):
        FirstTo(BASKETBALL, 4)
    # Seven frames are enough for first to four, and not for more: 5-4 would take nine.
    for many in (5, 8):
        with pytest.raises(ValueError, match=f"first to {many} can take .* snooker has 7"):
            FirstTo(snooker, many)
    for wrong in (0, True, 2.0):
        with pytest.raises(ValueError, match="whole number"):
            FirstTo(snooker, wrong)


@given(st.sampled_from([3, 5]), st.data())
@settings(max_examples=100, deadline=None)
def test_the_legal_tennis_scores_are_the_ones_play_can_reach(best_of, data):
    rules = TENNIS_RULES if best_of == 3 else tennis(5)
    need = best_of // 2 + 1
    state = (data.draw(st.integers(0, need - 1)), data.draw(st.integers(0, need - 1)))

    # Every way the remaining sets can fall, played out one set at a time.
    def ends(home_sets, away_sets):
        if need in (home_sets, away_sets):
            return {(home_sets, away_sets)}
        return ends(home_sets + 1, away_sets) | ends(home_sets, away_sets + 1)

    reachable = ends(*state)
    at = GameState(float(sum(state)), *state)
    legal = {s for s in product(range(need + 2), repeat=2) if rules.valid_final(at, *s)}
    assert legal == reachable
    # A table that pools every lead answers with reachable scores only, in its own proportions.
    table = Finish(need, need, reflect=False)
    leads = data.draw(st.lists(st.integers(-need + 1, need - 1), min_size=1, max_size=8))
    for lead in leads:
        rest = data.draw(st.sampled_from(sorted(ends(max(lead, 0), max(-lead, 0)))))
        table.update([lead], [rest[0] - max(lead, 0)], [rest[1] - max(-lead, 0)])
    sport = TENNIS if best_of == 3 else TENNIS_FIVE
    moment = f"end {sum(state)}S" if sum(state) else None
    if moment is None:
        return
    live = FinishLive(sport, {moment: table}, rules=rules, conditional=False)
    joint = table.joint([state[0] - state[1]], conditional=False)[0]
    raw = {
        (state[0] + h, state[1] + a): joint[h, a]
        for h, a in product(range(joint.shape[0]), range(joint.shape[1]))
        if joint[h, a] > 0
    }
    kept = {s: p for s, p in raw.items() if s in reachable}
    try:
        future = live.forecast(MATCH, checkpoint=sport.checkpoint(moment), state=at, at=None)
    except Unsupported as refused:
        assert not kept and "leaves no outcome" in str(refused)
        return
    found = mass(future)
    assert set(found) == set(kept) <= reachable
    for score, p in kept.items():
        assert found[score] == pytest.approx(p / sum(kept.values()))
    assert future.probability(home.wins()) + future.probability(away.wins()) == pytest.approx(1)
    removed = future.provenance.references.get("removed_by_rules", 0)
    assert removed == pytest.approx(1 - sum(kept.values()), abs=1e-9)


def test_a_forecast_keeps_only_the_scores_the_rules_allow():
    rows = [(101, 99, 0.3), (98, 104, 0.3), (100, 100, 0.2), (99, 99, 0.1), (90, 95, 0.1)]
    future = Future([Branch(1.0, (scores(rows),))], told(GAME))
    game = asked(BASKETBALL, future, key="nba")
    legal = game.forecast("pregame")
    # A whole game of basketball cannot end level. The rest keep their proportions.
    assert mass(legal) == pytest.approx(
        {(101, 99): 0.3 / 0.7, (98, 104): 0.3 / 0.7, (90, 95): 0.1 / 0.7}
    )
    assert legal.probability(home.wins()) == pytest.approx(3 / 7)
    assert legal.probability(home.score == away.score) == 0
    assert legal.provenance.references["removed_by_rules"] == pytest.approx(0.3)
    assert "0.3 of the model's probability" in legal.provenance.warnings[0]
    assert legal.forecast_id != future.forecast_id and not legal.provenance.counterfactual
    # Simulated games go the same way: the draws that cannot happen are dropped.
    drawn = Future([Branch(1.0, (scores(rows, exact=False),))], told(GAME))
    sampled = asked(BASKETBALL, drawn, key="nba").simulate("pregame")
    assert set(mass(sampled)) == {(101, 99), (98, 104), (90, 95)}
    assert not sampled.branches[0].blocks[0].exact
    # At the end of regulation the same level scores are legal, and nothing is touched.
    block = scores(rows)
    block = Block({k: block.columns[k] for k in (HOME, AWAY)}, block.weights, block.source)
    regulation = Future([Branch(1.0, (block,))], told(GAME, "regulation"))
    assert asked(BASKETBALL, regulation, key="nba").forecast("pregame") is regulation
    # A score below the one already on the board is never legal.
    state = GameState(1440.0, 95, 97)
    live = asked(BASKETBALL, future, "halftime", key="nba").forecast("halftime", state=state)
    assert set(mass(live)) == {(101, 99), (98, 104)}
    # A forecast that is legal as it stands is returned as it is: same object, same identity.
    clean = Future([Branch(1.0, (scores(rows[:2]),))], told(GAME))
    assert asked(BASKETBALL, clean, key="nba").forecast("pregame") is clean
    # Soccer has draws, and no event rules are needed to know a score never falls.
    match = EventKey("soccer", "epl", "2027", "s1")
    goals = Future([Branch(1.0, (scores([(1, 1, 0.5), (0, 2, 0.25), (2, 1, 0.25)]),))], told(match))
    assert asked(SOCCER, goals).forecast("pregame") is goals
    behind = asked(SOCCER, goals, "halftime").forecast("halftime", state=GameState(2700.0, 1, 0))
    assert mass(behind) == pytest.approx({(1, 1): 2 / 3, (2, 1): 1 / 3})
    # Nothing legal left is no forecast at all.
    lost = Future([Branch(1.0, (scores([(100, 100, 0.5), (88, 88, 0.5)]),))], told(GAME))
    with pytest.raises(Unsupported, match="leaves no outcome that the sport's rules allow"):
        asked(BASKETBALL, lost, key="nba").forecast("pregame")


def test_what_is_removed_carries_through_branches_and_linked_blocks():
    # Two cases of one forecast: most of the first is impossible, none of the second is.
    first = scores([(100, 100, 0.8), (101, 99, 0.2)])
    second = scores([(98, 104, 0.5), (110, 100, 0.5)])
    # A player's points forecast together with the home score, in a block of its own.
    linked = Block(
        {HOME: np.array([100, 100, 101, 101]), POINTS: np.array([20, 30, 20, 30])},
        np.array([0.6, 0.2, 0.05, 0.15]),
        "careless player",
    )
    future = Future(
        [Branch(0.5, (first, linked), {("game", "pace"): 99.0}), Branch(0.5, (second,))],
        told(GAME),
    )
    legal = lawful(future, BASKETBALL_RULES)
    # Each case is weighed by how much of it was possible.
    weights = [b.weight for b in legal.branches]
    assert weights == pytest.approx([0.1 / 0.6, 0.5 / 0.6])
    assert legal.provenance.references["removed_by_rules"] == pytest.approx(0.4)
    assert mass(legal) == pytest.approx(
        {(101, 99): 0.1 / 0.6, (98, 104): 0.25 / 0.6, (110, 100): 0.25 / 0.6}
    )
    # The player's points follow the home score they were forecast with: only 101 is left.
    changed = legal.branches[0]
    points = next(b for b in changed.blocks if POINTS in b.columns)
    left = {int(h): w for h, w in zip(points.columns[HOME], points.weights, strict=True) if w}
    assert set(left) == {101}
    thirty = legal.given(home.score == 101, assume="independent")
    assert thirty.probability(player("p1").points >= 30) == pytest.approx(0.75)
    # A point estimate described the case before anything was removed, so it goes.
    assert not changed.estimates and legal.branches[1].blocks == (second,)
    # A case with nothing possible drops out, and the forecast is the other case.
    gone = Future([Branch(0.5, (scores([(90, 90, 1.0)]),)), Branch(0.5, (second,))], told(GAME))
    only = lawful(gone, BASKETBALL_RULES)
    assert [b.weight for b in only.branches] == [1.0]
    assert only.provenance.references["removed_by_rules"] == pytest.approx(0.5)
    # Blocks that hold no final score are left alone.
    winner = Future(
        [Branch(1.0, (Block({RESULT: np.array([1, -1])}, np.array([0.5, 0.5]), "w"),))], told(GAME)
    )
    assert lawful(winner, BASKETBALL_RULES) is winner
    assert lawful(future, None) is future


def test_a_result_goes_with_its_score_and_scores_are_whole():
    nba, three = BASKETBALL_RULES.valid_result, TENNIS_RULES.valid_result
    # The side ahead at the end has won, whether the end is of regulation or of the event.
    assert nba(None, 1, 101, 99) and not nba(None, -1, 101, 99) and not nba(None, 0, 101, 99)
    assert nba(None, -1, 99, 101, regulation=True) and not nba(None, 1, 99, 101, regulation=True)
    # Level after regulation leaves the winner to overtime. Basketball has no draw at all.
    assert nba(None, 1, 100, 100, regulation=True) and nba(None, -1, 100, 100, regulation=True)
    assert not nba(None, 0, 100, 100, regulation=True) and not nba(None, 0)
    assert nba(None, 1) and not nba(None, 2) and not nba(None, 0.5)
    # Football may end level: then it is a draw, and after regulation anything may follow.
    nfl = FOOTBALL_RULES.valid_result
    assert nfl(None, 0, 20, 20) and not nfl(None, 1, 20, 20)
    assert nfl(None, 1, 20, 20, regulation=True) and nfl(None, 0, 20, 20, regulation=True)
    assert not nfl(None, 0, 21, 20)
    # Tennis has a winner, the one with more sets, and a match already won keeps its winner.
    assert three(None, 1, 2, 1) and not three(None, -1, 2, 1) and not three(None, 0)
    assert three(GameState(2.0, 2, 0), 1) and not three(GameState(2.0, 2, 0), -1)
    # No score is a fraction.
    assert not BASKETBALL_RULES.valid_final(None, 99.5, 99)
    assert BASKETBALL_RULES.valid_final(None, 100.0, 99)
    assert not TENNIS_RULES.valid_final(None, 2, 1.5) and TENNIS_RULES.valid_final(None, 2.0, 1.0)
    assert not timed_final(SOCCER, None, 1, 0.5)

    def held(rows, horizon="final", event=GAME):
        home_, away_, result_, weight = map(np.array, zip(*rows, strict=True))
        columns = {HOME: home_, AWAY: away_, RESULT: result_}
        return Future(
            [Branch(1.0, (Block(columns, weight / weight.sum(), "c"),))], told(event, horizon)
        )

    def alone(columns, weights, event=GAME):
        block = Block(columns, np.array(weights), "c")
        return Future([Branch(1.0, (block,))], told(event))

    # A legal score with the wrong winner is no outcome. Beside a right one it is removed.
    with pytest.raises(Unsupported, match="leaves no outcome"):
        asked(BASKETBALL, held([(101, 99, -1, 1.0)]), key="nba").forecast("pregame")
    mixed = held([(101, 99, -1, 0.25), (101, 99, 1, 0.5), (98, 104, -1, 0.25)])
    legal = asked(BASKETBALL, mixed, key="nba").forecast("pregame")
    assert legal.probability(home.wins()) == pytest.approx(2 / 3)
    assert legal.probability(home.wins() & (home.score < away.score)) == 0
    assert legal.provenance.references["removed_by_rules"] == pytest.approx(0.25)
    # After regulation a level score may go either way, and to no draw in basketball.
    level = held([(100, 100, 1, 0.4), (100, 100, -1, 0.4), (100, 100, 0, 0.2)], "regulation")
    kept = asked(BASKETBALL, level, key="nba").forecast("pregame")
    assert kept.probability(home.wins()) == pytest.approx(0.5)
    assert kept.provenance.references["removed_by_rules"] == pytest.approx(0.2)
    # A fraction of a point or of a set is removed like any other impossible score.
    parts = alone({HOME: np.array([99.5, 101.0]), AWAY: np.array([99.0, 99.0])}, [0.5, 0.5])
    assert mass(asked(BASKETBALL, parts, key="nba").forecast("pregame")) == {(101, 99): 1.0}
    sets = alone({HOME: np.array([2.0, 2.0]), AWAY: np.array([1.5, 1.0])}, [0.5, 0.5], MATCH)
    assert mass(asked(TENNIS, sets).forecast("pregame")) == {(2, 1): 1.0}
    # A result with no score beside it still has to be one the sport has.
    for sport, event, key in ((BASKETBALL, GAME, "nba"), (TENNIS, MATCH, "atp")):
        drawn = alone({RESULT: np.array([1, 0, -1])}, [0.5, 0.25, 0.25], event)
        decided = asked(sport, drawn, key=key).forecast("pregame")
        assert decided.probability(home.wins()) == pytest.approx(2 / 3)
        assert decided.provenance.references["removed_by_rules"] == pytest.approx(0.25)
    soccer = EventKey("soccer", "epl", "2027", "s1")
    as_given = alone({RESULT: np.array([1, 0, -1])}, [0.5, 0.25, 0.25], soccer)
    assert asked(SOCCER, as_given).forecast("pregame") is as_given


def test_a_competition_gets_rules_of_its_own_format(tmp_path):
    def scored(home_sets, away_sets):
        return Future([Branch(1.0, (scores([(home_sets, away_sets, 1.0)]),))], told(MATCH, "event"))

    # Tennis registered with no event rules is still played by tennis rules of its length.
    for sport, fine, wrong in (
        (TENNIS, (2, 1), [(2, 2), (3, 0), (1, 1)]),
        (TENNIS_FIVE, (3, 0), [(2, 0), (3, 3)]),
    ):
        given = scored(*fine)
        assert asked(sport, given).forecast("pregame") is given
        for score in wrong:
            with pytest.raises(Unsupported, match="leaves no outcome"):
                asked(sport, scored(*score)).forecast("pregame")
    # Rules of one length are refused for a sport of another, at registration and in a table.
    scope = Scope("tennis", "atp", "2027")
    with Ledger(tmp_path / "t.sqlite") as db:
        for sport, rules in (
            (TENNIS, tennis(5)),
            (TENNIS_FIVE, tennis(3)),
            (TENNIS_FIVE, TENNIS_RULES),
        ):
            adapter = Careless(sport, "pregame", scored(2, 0))
            with pytest.raises(ValueError, match="of another format than the one registered"):
                Engine().register(
                    "atp", sport, [adapter], view=db.view(scope), source="f", rules=rules
                )
            with pytest.raises(ValueError, match="as this adapter plays it"):
                FinishLive(sport, {"end 1S": Finish(3, 3, reflect=False)}, rules=rules)
        # Rules that differ only inside a set are of the same format.
        engine = Engine()
        engine.register(
            "atp",
            TENNIS_FIVE,
            [Careless(TENNIS_FIVE, "pregame", scored(3, 1))],
            view=db.view(scope),
            source="f",
            rules=tennis(5, final=10),
        )
        assert mass(engine.event("atp", "m1").forecast("pregame")) == {(3, 1): 1.0}


def test_cases_and_outcomes_of_no_or_next_to_no_probability():
    legal, illegal = scores([(101, 99, 1.0)]), scores([(100, 100, 1.0)])
    # A possible case that carries no probability cannot stand in for one that does.
    empty = Future([Branch(0.0, (legal,)), Branch(1.0, (illegal,))], told(GAME))
    with pytest.raises(Unsupported, match="leaves no outcome"):
        lawful(empty, BASKETBALL_RULES)
    # An impossible outcome is removed however little it carries, and the share is recorded.
    columns = {HOME: np.array([101, 100]), AWAY: np.array([99, 100])}
    for speck in (1e-18, 1e-12, 1e-300):
        block = Block(columns, np.array([1 - speck, speck]), "c")
        clean = lawful(Future([Branch(1.0, (block,))], told(GAME)), BASKETBALL_RULES)
        assert mass(clean) == {(101, 99): 1.0}
        assert clean.provenance.references["removed_by_rules"] == pytest.approx(speck, rel=1e-3)
        assert clean.provenance.references["removed_by_rules"] > 0
        assert not clean.provenance.warnings[-1].startswith("0 ")
    # A possible outcome is kept however little it carries, and then carries everything.
    for speck in (1e-18, 1e-300):
        block = Block(columns, np.array([speck, 1 - speck]), "c")
        clean = lawful(Future([Branch(1.0, (block,))], told(GAME)), BASKETBALL_RULES)
        assert mass(clean) == {(101, 99): 1.0}
        assert 1 - 1e-12 < clean.provenance.references["removed_by_rules"] < 1
    # Two cases that each keep next to nothing keep their proportion to each other.
    small = Block(columns, np.array([1e-200, 1.0]), "c")
    smaller = Block(
        {HOME: np.array([98, 100]), AWAY: np.array([104, 100])}, np.array([1e-203, 1.0]), "c"
    )
    both = lawful(
        Future([Branch(0.5, (small,)), Branch(0.5, (smaller,))], told(GAME)), BASKETBALL_RULES
    )
    assert mass(both) == pytest.approx({(101, 99): 1000 / 1001, (98, 104): 1 / 1001})
    assert [b.weight for b in both.branches] == pytest.approx([1000 / 1001, 1 / 1001])
    # Nor does it matter that what each keeps is smaller than any ordinary number.
    tiny = Block(columns, np.array([1e-318, 1.0]), "c")
    tinier = Block(
        {HOME: np.array([98, 100]), AWAY: np.array([104, 100])}, np.array([1e-321, 1.0]), "c"
    )
    ratio = (0.3 / 0.7) * (1e-318 / 1e-321)
    least = lawful(
        Future([Branch(0.3, (tiny,)), Branch(0.7, (tinier,))], told(GAME)), BASKETBALL_RULES
    )
    assert [b.weight for b in least.branches] == pytest.approx(
        [ratio / (1 + ratio), 1 / (1 + ratio)], rel=1e-9
    )
    # An impossible outcome that carries nothing is no reason to change a forecast.
    same = Future([Branch(1.0, (Block(columns, np.array([1.0, 0.0]), "c"),))], told(GAME))
    assert lawful(same, BASKETBALL_RULES) is same
    # A case of no probability with only impossible outcomes drops out and nothing is lost.
    mixed = Future([Branch(1.0, (legal,)), Branch(0.0, (illegal,))], told(GAME))
    kept = lawful(mixed, BASKETBALL_RULES)
    assert [b.weight for b in kept.branches] == [1.0]
    assert kept.provenance.references["removed_by_rules"] == 0
