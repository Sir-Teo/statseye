"""Tables ordered by a competition's own rules, with each step kept and no tie broken by us."""

import json

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye.engine.season import (
    Competition,
    Fixture,
    Ranking,
    Result,
    Table,
    Team,
    rank,
    rank_many,
)
from statseye.engine.season.nba import RANKING, nba

ALL = ("each_other", "leader", "division", "conference", "eligible_own", "eligible_other", "margin")


def pool(*divisions, **more):
    """Teams named for where they play: E1a is in the East, division E1."""
    teams = tuple(
        Team(f"{d}{x}", groups={"conference": d[0], "division": d})
        for d, size in divisions
        for x in "abcdefgh"[:size]
    )
    fields = dict(sport="basketball", key="pool", season="1", version="1", teams=teams)
    return Competition(**{**fields, "ranking": RANKING, **more})


def table(competition, won, margin=None, drew=()):
    """A table from wins such as ``("a", "b", 2)``: a beat b twice."""
    at = {t: i for i, t in enumerate(competition.ids)}
    n = len(at)
    wins, draws = np.zeros((n, n), int), np.zeros((n, n), int)
    for a, b, k in won:
        wins[at[a], at[b]] += k
    for a, b, k in drew:
        draws[at[a], at[b]] += k
        draws[at[b], at[a]] += k
    if margin is not None:
        margin = np.array([margin.get(t, 0) for t in competition.ids])
    return Table(wins, draws, margin, None)


def both(competition, held):
    """The order by ``rank``, which ``rank_many`` must also give."""
    found = rank(competition, held)
    many = rank_many(
        competition,
        held.wins[None],
        held.draws[None],
        None if held.margin is None else held.margin[None],
        None if held.scored is None else held.scored[None],
    )
    for i, team in enumerate(competition.ids):
        seed = found.seed(team)
        assert bool(many.tied[0, i]) == (seed is None), team
        if seed is not None:
            assert many.seed[0, i] == seed, team
    return found


ONE = Ranking(two=("each_other", "margin"), many=("each_other", "margin"))


def plain(*names, ranking=ONE, **more):
    teams = tuple(Team(t) for t in names)
    return Competition("basketball", "p", "1", "1", teams, ranking=ranking, **more)


def test_a_tie_among_three_is_by_the_games_among_the_three():
    """All 3-3. Among themselves a is 3-1, b 2-2 and c 1-3, whatever their margins say."""
    more = plain("a", "b", "c", "d", "e")
    held = table(
        more,
        [("a", "b", 1), ("b", "a", 1), ("a", "c", 2), ("b", "c", 1), ("c", "b", 1)]
        + [("d", "a", 2), ("d", "b", 1), ("b", "d", 1), ("c", "d", 2), ("d", "e", 2)],
        {"a": -9, "b": 0, "c": 50},
    )
    found = both(more, held)
    assert found.records["a"] == found.records["b"] == found.records["c"] == (3, 0, 3)
    assert found.records["d"] == (5, 0, 3) and len(found.steps) == 1
    assert found.steps[0].values == {"a": (3.0, 4), "b": (2.0, 4), "c": (1.0, 4)}
    assert found.orders["p"] == (("d",), ("a",), ("b",), ("c",), ("e",))


def test_the_two_left_start_from_the_first_criterion_again():
    """Placed apart from a by margin, b and c go back to their own game, which b won."""
    toy = plain("a", "b", "c", ranking=Ranking(two=("each_other",), many=("margin",)))
    ring = [("a", "b", 1), ("b", "c", 1), ("c", "a", 1)]
    found = both(toy, table(toy, ring, {"a": 5, "b": 1, "c": 1}))
    assert found.orders["p"] == (("a",), ("b",), ("c",))
    assert [(s.tied, s.criterion) for s in found.steps] == [
        (("a", "b", "c"), "margin"),
        (("b", "c"), "each_other"),
    ]


def test_games_among_the_tied_are_a_share_and_not_a_count():
    """All level. Among the three a won 3 of 6 and b 2 of 3: more wins, and a lesser share."""
    toy = plain("a", "b", "c", "x", "y")
    won = [("a", "c", 2), ("c", "a", 2), ("a", "b", 1), ("b", "a", 1)]
    won += [("b", "c", 1), ("c", "x", 1), ("x", "b", 1), ("x", "y", 1)]
    held = table(toy, won, {})
    found = both(toy, held)
    assert [found.records[t] for t in "abc"] == [(3, 0, 3), (2, 0, 2), (3, 0, 3)]
    assert found.steps[0].values == {"a": (3.0, 6), "b": (2.0, 3), "c": (2.0, 5)}
    assert found.orders["p"] == (("x",), ("b",), ("a",), ("c",), ("y",))


def test_a_division_leader_goes_ahead_whatever_the_margin():
    """Level at 2-2 with no games against each other. E1a leads its division, E2b does not."""
    pair = pool(("E1", 2), ("E2", 2), ("W1", 2))
    won = [("E1a", "E1b", 2), ("W1a", "E1a", 2), ("E2b", "W1a", 2), ("E2a", "E2b", 2)]
    won += [("E2a", "W1a", 1), ("W1b", "E1b", 1)]
    found = both(pair, table(pair, won, {"E1a": -90, "E2b": 90}))
    assert found.leaders["E1"] == "E1a" and found.leaders["E2"] == "E2a"
    assert found.orders["E"] == (("E2a",), ("E1a",), ("E2b",), ("E1b",))
    kinds = [(s.criterion, s.result) for s in found.steps if s.tied == ("E1a", "E2b")]
    assert kinds == [("each_other", "not applicable"), ("leader", "split")]


def test_a_tie_for_a_division_is_broken_first_and_only_for_that():
    """E1a and E1b share the lead, with E2a level too. E1a leads, having beaten E1b.

    The tie among three then puts the leader of a division first: E1a
    and E2a both lead theirs, so E1b is last however it did in between.
    """
    three = pool(("E1", 2), ("E2", 1), ("W1", 1))
    won = [("E1a", "E1b", 1), ("E1b", "E2a", 2), ("W1a", "E1a", 1), ("E2a", "W1a", 2)]
    found = both(three, table(three, won, {"E1a": 1, "E2a": 2}))
    assert {found.records[t] for t in ("E1a", "E1b", "E2a")} == {(1, 0, 1), (2, 0, 1), (2, 0, 2)}
    level = won + [("W1a", "E1b", 1)]
    found = both(three, table(three, level, {"E1a": 1, "E2a": 2}))
    assert found.records["E1b"] == (2, 0, 2) and found.leaders == {
        "E1": "E1a",
        "E2": "E2a",
        "W1": "W1a",
    }
    assert [s.purpose for s in found.steps][0] == "leader"
    assert "leader" not in {s.criterion for s in found.steps if s.purpose == "leader"}
    assert found.seed("E1b") == 3


def test_who_leads_a_division_is_not_settled_by_leading_it():
    """Two level for a lead that nothing breaks: nobody is said to lead, and it is unknown."""
    pair = pool(
        ("E1", 2),
        ("W1", 2),
        ranking=Ranking(level="conference", two=("leader", "margin"), many=(), leaders="division"),
    )
    found = both(pair, table(pair, [("E1a", "E1b", 1), ("E1b", "E1a", 1), ("W1a", "W1b", 1)], {}))
    assert found.leaders["E1"] is None and found.unresolved == (("E1a", "E1b"),)
    last = found.steps[-1]
    assert last.criterion == "leader" and last.result == "unknown"
    assert last.values == {"E1a": None, "E1b": None}


def test_everyone_level_with_the_last_eligible_team_is_eligible():
    """Two are eligible. Three share the second-best record, so all four are."""
    rules = Ranking(level="conference", two=("eligible_own",), many=("eligible_own",), eligible=2)
    east = pool(("E1", 6), ranking=rules)
    a, b, c, d, e, f = (f"E1{x}" for x in "abcdef")
    won = [(a, b, 1), (a, c, 1), (b, f, 1), (c, f, 1), (d, e, 1), (e, d, 1), (b, d, 1), (d, c, 1)]
    won += [(c, e, 1), (e, b, 1)]
    held = table(east, won)
    found = both(east, held)
    records = [found.records[t] for t in (a, b, c, d, e, f)]
    assert records == [(2, 0, 0), (2, 0, 2), (2, 0, 2), (2, 0, 2), (2, 0, 2), (0, 0, 2)]
    # Against a, b, c, d and e: b beat d, c beat e, d beat e and c, e beat d and b.
    step = found.steps[0]
    assert step.values == {b: (1.0, 3), c: (1.0, 3), d: (2.0, 4), e: (2.0, 4)}
    assert found.orders["E"] == ((a,), (d, e), (b, c), (f,))


def test_what_is_not_known_stops_the_order_there():
    toy = plain("a", "b")
    split = [("a", "b", 1), ("b", "a", 1)]
    found = both(toy, table(toy, split))
    assert found.steps[-1].result == "unknown" and found.unresolved == (("a", "b"),)
    assert found.holder("p", 1) is None and not found.resolved
    assert both(toy, table(toy, split, {"a": 1, "b": -1})).orders["p"] == (("a",), ("b",))
    # Nobody's name, and nobody's place in the file, decides.
    other = plain("b", "a")
    assert both(other, table(other, split, {})).unresolved == (("a", "b"),)
    with pytest.raises(KeyError):
        found.seed("z")


def test_one_result_without_a_score_leaves_every_margin_unknown():
    toy = plain("a", "b", "c")
    games = [("a", "b", Result.score(9, 1)), ("b", "a", Result.score(2, 1)), ("b", "c", Result(1))]
    settled = [
        Fixture(f"g{i}", "regular", *g[:2], "settled", result=g[2]) for i, g in enumerate(games)
    ]
    assert Table.of(toy, settled).margin is None and Table.of(toy, settled[:2]).margin[0] == 7
    assert rank(toy, Table.of(toy, settled[:2])).seed("a") == 1


def test_points_with_draws_and_what_follows_them():
    rules = Ranking(
        order="points", two=("margin", "scored", "each_other"), many=("margin", "scored")
    )
    league = plain("a", "b", "c", ranking=rules, draws=True, points=(3, 1, 0))
    # a: a win and a loss, 3. b: three draws, 3. c: 2 draws, a win, 5.
    held = table(
        league,
        [("a", "b", 0), ("c", "a", 1), ("a", "c", 1)],
        {"a": 2, "b": 2, "c": -4},
        drew=[("b", "c", 2), ("a", "b", 1)],
    )
    found = rank(league, held)
    assert found.records == {"a": (1, 1, 1), "b": (0, 3, 0), "c": (1, 2, 1)}
    assert found.orders["p"] == (("c",), ("a",), ("b",))
    few = Table(held.wins, held.draws, held.margin, np.array([3, 4, 5]))
    assert both(league, few).orders["p"][0] == ("c",)
    assert "1-1-1" in str(found)
    with pytest.raises(ValueError, match="worth"):
        rank(plain("a", "b", ranking=Ranking(order="points")), held)


def test_every_step_can_be_read_back():
    toy = plain("a", "b")
    found = rank(toy, table(toy, [("a", "b", 2), ("b", "a", 1)], {"a": 4, "b": -4}))
    assert found.steps == () and found.seed("a") == 1
    found = rank(toy, table(toy, [("a", "b", 1), ("b", "a", 1)], {"a": 4, "b": -4}))
    record = json.loads(json.dumps(found.to_dict()))
    assert record["steps"][1]["text"].startswith("points scored less") and record["resolved"]
    assert [str(s) for s in found.explain("a")] == [
        "a = b · record in the games among the tied teams: level (a 1 of 2, b 1 of 2)",
        "a = b · points scored less points conceded, in all games: split (a 4, b -4)",
    ]
    for wrong in (
        dict(order="elo"),
        dict(two=("coin",)),
        dict(two=("leader",)),
        dict(two=("eligible_own",)),
    ):
        with pytest.raises(ValueError):
            Ranking(**wrong)


SHAPES = [
    pool(
        ("E1", 3),
        ("E2", 3),
        ("W1", 3),
        ("W2", 3),
        ranking=Ranking(
            level="conference",
            two=ALL,
            many=("leader", *(c for c in ALL if c not in ("leader", "eligible_other"))),
            leaders="division",
            eligible=2,
        ),
    ),
    pool(
        ("E1", 2),
        ("E2", 4),
        ("W1", 2),
        ("W2", 2),
        ranking=Ranking(
            level="conference",
            two=("division", "eligible_other", "each_other"),
            many=("conference", "each_other", "leader"),
            leaders="division",
            eligible=3,
        ),
    ),
    plain(
        *"abcdef",
        draws=True,
        points=(3, 1, 0),
        ranking=Ranking(
            order="points",
            two=("margin", "scored", "each_other"),
            many=("each_other", "margin", "wins"),
        ),
    ),
]


@settings(max_examples=60, deadline=None)
@given(
    seed=st.integers(0, 2**32 - 1),
    shape=st.integers(0, 2),
    top=st.integers(1, 3),
    scores=st.booleans(),
)
def test_many_tables_at_once_are_ordered_as_each_one_is(seed, shape, top, scores):
    """Few games make many ties, of every size, among leaders and the last eligible."""
    competition, rng = SHAPES[shape], np.random.default_rng(seed)
    n, rows = len(competition.ids), 40
    wins = rng.integers(0, top + 1, (rows, n, n)) * (rng.random((rows, n, n)) < 0.6)
    wins[:, range(n), range(n)] = 0
    draws = np.zeros_like(wins)
    if competition.draws:
        upper = np.triu(rng.integers(0, 2, (rows, n, n)), 1)
        draws = upper + upper.transpose(0, 2, 1)
    margin = rng.integers(-2, 3, (rows, n)) if scores else None
    scored = rng.integers(0, 3, (rows, n)) if scores else None
    many = rank_many(competition, wins, draws, margin, scored)
    for i in range(rows):
        one = Table(wins[i], draws[i], *(None if x is None else x[i] for x in (margin, scored)))
        found = rank(competition, one)
        for j, team in enumerate(competition.ids):
            assert bool(many.tied[i, j]) == (found.seed(team) is None)
            assert found.seed(team) in (None, many.seed[i, j])


def test_whole_nba_tables_too():
    league, rng = nba(2027), np.random.default_rng(7)
    n, rows = 30, 60
    wins = np.zeros((rows, n, n), int)
    for a in range(n):
        for b in range(a + 1, n):
            k = int(rng.integers(2, 5))
            won = rng.binomial(k, 0.5, rows)
            wins[:, a, b], wins[:, b, a] = won, k - won
    margin = rng.integers(-5, 6, (rows, n))
    many = rank_many(league, wins, None, margin)
    stood = 0
    for i in range(rows):
        found = rank(league, Table(wins[i], np.zeros((n, n), int), margin[i]))
        stood += len(found.unresolved)
        for j, team in enumerate(league.ids):
            assert (found.seed(team) is None) == bool(many.tied[i, j])
            assert found.seed(team) in (None, many.seed[i, j])
    assert stood < rows


def test_an_order_does_not_depend_on_what_teams_are_called():
    """Renamed so that their IDs sort the other way, the same teams finish the same."""
    competition, rng = SHAPES[0], np.random.default_rng(3)
    ids, n = competition.ids, 12
    names = {t: f"z{n - i:02}" for i, t in enumerate(ids)}
    turned = Competition(
        "basketball",
        "pool",
        "1",
        "1",
        ranking=competition.ranking,
        teams=tuple(Team(names[t.id], groups=t.groups) for t in competition.teams),
    )
    back = [turned.ids.index(names[t]) for t in ids]
    for _ in range(150):
        wins = rng.integers(0, 2, (n, n))
        wins[range(n), range(n)] = 0
        margin = rng.integers(-1, 2, n)
        other = np.zeros((n, n), int)
        other[np.ix_(back, back)] = wins
        shifted = np.zeros(n, int)
        shifted[back] = margin
        none = np.zeros((n, n), int)
        one, two = (
            rank(competition, Table(wins, none, margin)),
            rank(turned, Table(other, none, shifted)),
        )
        assert [one.seed(t) for t in ids] == [two.seed(names[t]) for t in ids]
