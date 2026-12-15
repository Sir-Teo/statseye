"""Legal outcomes: what the rules allow as a final score, whatever a model says is likely."""

from datetime import UTC, datetime
from itertools import product

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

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
from statseye.engine.rules import BASKETBALL_RULES, FOOTBALL_RULES, TENNIS_RULES, tennis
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
    # Football and soccer may end level. Soccer needs no event rules to say so.
    assert FOOTBALL_RULES.valid_final(at, 50, 50) and not FOOTBALL_RULES.valid_final(at, 49, 50)
    soccer = final_rule(SOCCER)
    assert soccer(GameState(2700.0, 1, 0), 1, 1) and not soccer(GameState(2700.0, 1, 0), 0, 1)
    assert timed_final(SOCCER, None, 0, 0) and not timed_final(BASKETBALL, None, 0, 0)
    # Without a clock only the event rules know, and without them nothing is checked.
    assert final_rule(TENNIS) is None and final_rule(TENNIS, TENNIS_RULES) is not None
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
    assert "0.3000 of the model's probability" in legal.provenance.warnings[0]
    assert legal.forecast_id != future.forecast_id and not legal.provenance.counterfactual
    # Simulated games go the same way: the draws that cannot happen are dropped.
    drawn = Future([Branch(1.0, (scores(rows, exact=False),))], told(GAME))
    sampled = asked(BASKETBALL, drawn, key="nba").simulate("pregame")
    assert set(mass(sampled)) == {(101, 99), (98, 104), (90, 95)}
    assert not sampled.branches[0].blocks[0].exact
    # At the end of regulation the same level scores are legal, and nothing is touched.
    regulation = Future([Branch(1.0, (scores(rows),))], told(GAME, "regulation"))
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
    legal = lawful(future, BASKETBALL_RULES.valid_final)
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
    only = lawful(gone, BASKETBALL_RULES.valid_final)
    assert [b.weight for b in only.branches] == [1.0]
    assert only.provenance.references["removed_by_rules"] == pytest.approx(0.5)
    # Blocks that hold no final score are left alone.
    winner = Future(
        [Branch(1.0, (Block({RESULT: np.array([1, -1])}, np.array([0.5, 0.5]), "w"),))], told(GAME)
    )
    assert lawful(winner, BASKETBALL_RULES.valid_final) is winner
    assert lawful(future, None) is future
