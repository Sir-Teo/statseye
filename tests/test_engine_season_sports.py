"""A soccer league with draws and a tennis knockout, on the runtime basketball uses."""

import json
import os
import random
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import product
from math import exp, factorial

import numpy as np
import pytest

from statseye.engine.future import EventKey, Unsupported
from statseye.engine.grammar import Action
from statseye.engine.season import (
    Competition,
    Fixture,
    Goals,
    Law,
    Listing,
    Matchup,
    Matrix,
    Ranking,
    Result,
    Table,
    Team,
    freeze,
    knockout,
    rank,
    rank_many,
    synthetic,
)
from statseye.engine.season import soccer as soccer_season
from statseye.engine.season.explore import explain, save
from statseye.engine.season.soccer import RANKING, premier_league
from statseye.engine.season.tennis import LINES, SIZES, Match, Serves, check_draw, game, tour_draw
from statseye.engine.tennis import TENNIS_RULES, tennis

SOCCER = os.environ.get("STATSEYE_SOCCER_EVENTS")
NOON = datetime(2026, 11, 1, 12, tzinfo=UTC)
IDS = ("A", "B", "C", "D")


def cup(ids=IDS, games=None, **more):
    """A small league by the Premier League's criteria."""
    more.setdefault("places", {"champion": (1,), "relegated": (len(ids),)})
    return Competition(
        sport="soccer", key="toy", season="2027", version="toy.1",
        teams=tuple(Team(t) for t in ids), games=games or 2 * (len(ids) - 1), draws=True,
        points=(3, 1, 0), ranking=more.pop("ranking", RANKING), **more,
    )  # fmt: skip


def season(rules, scores, left=()):
    """Results as home, away and their goals, and then pairs still to play."""
    listings = [
        Listing(
            source="toy", id=f"g{i:03}", home=row[0], away=row[1],
            starts=NOON + timedelta(days=i - len(scores)),
            result=Result.score(*row[2:]) if len(row) > 2 else None,
        )
        for i, row in enumerate([*scores, *left])
    ]  # fmt: skip
    return freeze(rules, listings, NOON - timedelta(hours=1))


def test_a_table_by_points_worked_out_by_hand():
    rules = cup(IDS, games=3)
    held = season(
        rules,
        [("A", "B", 2, 1), ("C", "D", 0, 0), ("A", "C", 1, 1), ("B", "D", 4, 0),
         ("D", "A", 1, 0), ("C", "B", 0, 1)],
    )  # fmt: skip
    table = held.standings()
    # B 6 points. A 4 and D 4: A is level on goals and D three down. C 2.
    assert table.orders["toy"] == (("B",), ("A",), ("D",), ("C",))
    assert dict(table.points) == {"A": 4, "B": 6, "C": 2, "D": 4}
    assert [s.criterion for s in table.steps] == ["margin"]
    assert "B  2-0-1  6" in str(table) and table.to_dict()["points"]["B"] == 6


def test_games_between_level_clubs_count_only_once_all_is_played():
    # A and B are level on points, goal difference and goals. A took four points off B.
    first = [("A", "B", 1, 0), ("B", "A", 1, 1), ("A", "C", 0, 1), ("B", "C", 1, 0)]
    rules = cup(("A", "B", "C"), games=4)
    part = season(rules, first, [("C", "A"), ("C", "B")])
    assert part.standings().orders["toy"][0] == ("A", "B") or not part.standings().resolved
    steps = {s.criterion for s in part.standings().steps}
    assert steps <= {"margin", "scored"}
    whole = season(rules, [*first, ("C", "A", 1, 1), ("C", "B", 0, 0)])
    table = whole.standings()
    marks = {t: (table.points[t], table.margins[t]) for t in "AB"}
    assert marks == {"A": (5, 0), "B": (5, 0)}


def level_pair(one, two):
    """A and B meet twice with these scores, and end level on points and all goals with C's help."""
    rules = cup(("A", "B", "C", "D"), games=4)
    (h1, a1), (h2, a2) = one, two
    a, b = Counter(), Counter()
    for who, mine, yours in ((a, h1, a1), (a, a2, h2), (b, a1, h1), (b, h2, a2)):
        who["points"] += 3 if mine > yours else mine == yours
        who["for"] += mine
        who["against"] += yours
    rows = [("A", "B", h1, a1), ("B", "A", h2, a2)]
    # The other two games of each make up the difference exactly, found by looking.
    for x in product(range(4), repeat=4):
        for y in product(range(4), repeat=4):
            aa, bb = a.copy(), b.copy()
            for who, z in ((aa, x), (bb, y)):
                for mine, yours in (z[:2], z[2:]):
                    who["points"] += 3 if mine > yours else mine == yours
                    who["for"] += mine
                    who["against"] += yours
            if all(aa[k] == bb[k] for k in ("points", "for", "against")):
                rows += [("A", "C", *x[:2]), ("A", "D", *x[2:])]
                rows += [("B", "C", *y[:2]), ("B", "D", *y[2:])]
                return season(rules, [*rows, ("C", "D", 0, 0), ("D", "C", 0, 0)])
    raise AssertionError("no such season")


@pytest.mark.parametrize(
    ("one", "two", "first", "by"),
    [
        (((1, 0)), (1, 1), "A", "each_other"),
        ((0, 2), (0, 1), "B", "each_other_away"),
        ((1, 0), (2, 1), "A", "each_other_away"),
        ((2, 1), (1, 0), "B", "each_other_away"),
        ((1, 1), (1, 1), None, "each_other_away"),
    ],
)
def test_then_points_between_them_then_goals_away_and_then_nothing(one, two, first, by):
    held = level_pair(one, two)
    table = held.standings()
    steps = [s for s in table.steps if set(s.tied) == {"A", "B"}]
    assert [s.criterion for s in steps][:2] == ["margin", "scored"] and steps[-1].criterion == by
    tiers = [p for p in table.orders["toy"] if set(p) & {"A", "B"}]
    assert tiers == ([("A", "B")] if first is None else [(first,), ("B" if first == "A" else "A",)])


def test_many_tables_are_ordered_as_each_one_alone():
    """Small scores, so that clubs end level often, against the procedure that keeps its steps."""
    rng, rules = np.random.default_rng(5), cup(IDS)
    pairs = [(a, b) for a in IDS for b in IDS if a != b]
    tables, used = [], Counter()
    for _ in range(1500):
        rows = [Fixture(f"{a}{b}", "regular", a, b, "settled",
                        result=Result.score(*map(int, rng.integers(0, 2, 2)))) for a, b in pairs]  # fmt: skip
        tables.append(Table.of(rules, rows))
    stack = lambda name: np.stack([getattr(t, name) for t in tables])  # noqa: E731
    places = rank_many(rules, *(stack(n) for n in ("wins", "draws", "margin", "scored", "away")))
    for row, table in enumerate(tables):
        alone = rank(rules, table)
        used.update(s.criterion for s in alone.steps if s.result == "split")
        for i, team in enumerate(IDS):
            seed = alone.seed(team)
            assert places.tied[row, i] == (seed is None)
            if seed is not None:
                assert places.seed[row, i] == seed
    assert min(used[c] for c in ("margin", "scored", "each_other", "each_other_away")) > 5
    # With a game to come, the last criteria are not used yet.
    early = rank_many(cup(IDS, games=7), *(stack(n) for n in
                      ("wins", "draws", "margin", "scored", "away")))  # fmt: skip
    for row in range(0, 1500, 25):
        alone = rank(cup(IDS, games=7), tables[row])
        assert [alone.seed(t) is None for t in IDS] == early.tied[row].tolist()
    assert early.tied.sum() > places.tied.sum()
    # Without what was scored away, what only that could part stays level.
    blind = rank_many(rules, *(stack(n) for n in ("wins", "draws", "margin", "scored")))
    assert blind.tied.sum() > places.tied.sum()


def test_every_outcome_of_the_last_round_adds_up_to_the_exact_answer():
    rules = cup(("A", "B", "C", "D"), games=1, places={"champion": (1,), "relegated": (3, 4)})
    given = {("A", "B"): (0.5, 0.2, 0.3), ("C", "D"): (0.4, 0.4, 0.2)}
    held = season(rules, [], [("A", "B"), ("C", "D")])
    future = held.simulate(exact=True, provider=Matrix(given))
    # Nobody's goals are known. A has it when it wins and the others draw. Two winners, or
    # two draws, leave it open.
    a = future.estimate(future.team("A").champion)
    assert a.low == pytest.approx(0.5 * 0.4) and a.high == pytest.approx(0.5 + 0.2 * 0.4)
    b = future.estimate(future.team("B").finishes("relegated"))
    # B is in the last two when it loses, and when all four are level nothing says.
    assert b.low == pytest.approx(0.5) and b.unresolved == pytest.approx(0.2 * 0.4 + 0.2 * 0.6)
    assert future.team("A").points.mean() == pytest.approx(3 * 0.5 + 0.2)


def test_a_tie_matters_only_where_it_crosses_a_line():
    rules = cup(("A", "B", "C", "D"), games=1, places={"top": (1, 2), "champion": (1,)})
    held = season(rules, [("A", "B", 1, 0)], [("C", "D")])
    future = held.simulate(exact=True, provider=Matrix({("C", "D"): (1.0, 0.0, 0.0)}))
    top = future.estimate(future.team("A").finishes("top"))
    title = None
    # The margin of C's win is not known, so A and C share first. Both are in the top two.
    assert (top.probability, top.unresolved) == (1.0, 0.0)
    with pytest.raises(Unsupported, match="open in every season"):
        title = future.estimate(future.team("A").champion)
    assert title is None
    assert future.standings()[0]["place:top"] == 1.0 and future.standings()[0]["champion"] is None


def test_goals_are_two_poisson_counts():
    given = Goals({"A": 1.5, "B": 0.8}, {"A": 0.9, "B": 1.1}, base=1.2, home=1.25)
    ask = Matchup("A", "B", "regular", level=True)
    x, y = given.rates(ask)
    assert (x, y) == pytest.approx((1.2 * 1.25 * 1.5 * 1.1, 1.2 * 0.8 * 0.9))
    law = given.law(ask)
    poisson = lambda rate, k: exp(-rate) * rate**k / factorial(k)  # noqa: E731
    for h, a in product(range(5), repeat=2):
        (at,) = np.flatnonzero((law.home == h) & (law.away == a))
        assert law.chance[at] == pytest.approx(poisson(x, h) * poisson(y, a), rel=1e-9)
        assert law.winner[at] == (h > a) - (h < a)
    # One number picks the score, so a better home side only ever moves it one way.
    assert (np.diff(law.margin) >= 0).all()
    assert (law.chance @ law.home, law.chance @ law.away) == pytest.approx((x, y), rel=1e-8)
    neutral = given.rates(replace(ask, neutral=True))
    assert neutral[0] == pytest.approx(x / 1.25) and neutral[1] == y
    with pytest.raises(Unsupported, match="extra time"):
        given.law(replace(ask, level=False))
    with pytest.raises(Unsupported, match="no rates"):
        given.law(replace(ask, away="Z"))
    for bad in ({"A": 0.0, "B": 1.0}, {"A": 1.0}):
        with pytest.raises(ValueError):
            Goals(bad, {"A": 1, "B": 1}, base=1, home=1)


def test_a_simulated_league_agrees_with_its_own_paths():
    held = synthetic.league()
    future = held.simulate(400, seed=9)
    assert len(held.remaining) == 80 and held.audit().ready
    titles = future.championship_odds()
    assert sum(c.probability * (1 - c.unresolved) for c in titles.values()) == pytest.approx(
        1 - max(c.unresolved for c in titles.values()), abs=0.02
    )
    down = [future.estimate(future.team(t).finishes("relegated")) for t in held.competition.ids]
    assert sum(c.probability for c in down) == pytest.approx(3, abs=0.02)
    for draw in (0, 7, 133):
        path = future.path(draw)
        table = path.standings
        for i, team in enumerate(held.competition.ids):
            assert table.records[team][0] == future._held["wins"][draw, i]
            assert table.margins[team] == future._held["margin"][draw, i]
            seed = table.seed(team)
            assert future._held["tied"][draw, i] == (seed is None)
            assert seed is None or seed == future._held["seed"][draw, i]
        assert path.champion == table.holder("league-format", 1)
        # Going on from half way, the same numbers give the same end.
        rest = path.upto(40).simulate(draw + 1, seed=9, provider=held.provider)
        assert (rest._held["seed"][draw] == future._held["seed"][draw]).all()
    other = held.scenario(force={held.remaining[0].id: None}).simulate(400, seed=9)
    assert (other._column(("fixture", held.remaining[0].id)) == 0).all()
    summary = future.compare(other).summary()
    assert {"champion", "place:relegated", "wins"} <= set(summary)
    with pytest.raises(Unsupported, match="no places are called"):
        future.team("pelham").finishes("europe")
    with pytest.raises(Unsupported):
        future.playoff_picture()


def test_low_scores_leave_ties_that_each_season_breaks_as_its_own_table_does():
    ids = ("A", "B", "C", "D")
    pairs = [(a, b) for a in ids for b in ids if a != b]
    rates = dict.fromkeys(ids, 1.0)
    future = season(cup(ids), [(*pairs[0], 0, 1)], pairs[1:]).simulate(
        800, seed=3, provider=Goals(rates, rates, base=0.5, home=1.1)
    )
    used, shared = Counter(), 0
    for draw in range(800):
        path = future.path(draw)
        used.update(s.criterion for s in path.standings.steps if s.result == "split")
        for i, team in enumerate(ids):
            seed = path.standings.seed(team)
            assert future._held["tied"][draw, i] == (seed is None)
            assert seed is None or seed == future._held["seed"][draw, i]
        first = path.standings.orders["toy"][0]
        assert path.champion == (first[0] if len(first) == 1 else None)
        shared += len(first) > 1
    assert used["each_other_away"] > 3 and shared > 3


def test_places_are_declared_within_the_table():
    for places in ({"x": (0,)}, {"x": (5,)}, {"x": ()}, {"x": (1, 1)}):
        with pytest.raises(ValueError, match="places 1 to 4"):
            cup(places=places)
    with pytest.raises(ValueError, match="only where a ranking"):
        cup(ranking=None)
    with pytest.raises(ValueError, match="bracket decides"):
        cup(places={"champion": (1,)}, bracket=knockout(IDS))
    assert cup().id != cup(places={"champion": (1,)}).id
    assert "places" not in cup(places={}).to_dict()
    assert cup().capabilities()["title"]["supported"]
    assert not cup(places={}).capabilities()["title"]["supported"]
    with pytest.raises(ValueError, match="twenty clubs"):
        premier_league(2025, IDS)


@pytest.mark.skipif(not SOCCER, reason="set STATSEYE_SOCCER_EVENTS to the public soccer data set")
def test_the_real_league_table_of_2018():
    whole = soccer_season.archive(SOCCER)
    table = whole.standings()
    called = {t.id: t.name for t in whole.competition.teams}
    order = [called[t] for (t,) in table.orders["premier-league"]]
    assert order[:4] == ["Manchester City", "Manchester United", "Tottenham Hotspur", "Liverpool"]
    assert order[-3:] == ["Swansea City", "Stoke City", "West Bromwich Albion"]
    points = {called[t]: p for t, p in table.points.items()}
    assert points["Manchester City"] == 100 and points["West Bromwich Albion"] == 31
    # Three clubs ended on 44 and two on 33, parted by goal difference.
    assert [t for t in order if points[t] == 44] == [
        "Newcastle United", "Crystal Palace", "AFC Bournemouth",
    ]  # fmt: skip
    assert {s.criterion for s in table.steps} == {"margin"}
    part = soccer_season.archive(SOCCER, as_of="2018-03-01T12:00:00Z")
    assert len(part.remaining) == 101 and part.audit().ready and not part.audit().prospective


# Tennis.


def test_a_game_and_a_tiebreak_by_their_closed_forms():
    for p in (0.3, 0.5, 0.62, 0.8):
        q = 1 - p
        love = p**4 * (1 + 4 * q + 10 * q * q)
        assert game(p) == pytest.approx(love + 20 * p**3 * q**3 * p * p / (p * p + q * q))
        assert game(p, no_ad=True) == pytest.approx(love + 20 * p**4 * q**3)
        assert game(p, 3, 2) == pytest.approx(p + q * game(p, 3, 3))
    even = Match(0.6, 0.6)
    assert even.breaker(7, "home") == pytest.approx(0.5) and even.chance() == pytest.approx(0.5)
    # Whoever serves first gains nothing from it, in any match.
    for home, away in ((0.7, 0.55), (0.61, 0.66)):
        one = Match(home, away)
        assert one.set(1, "home") == pytest.approx(one.set(1, "away"))
        assert one.breaker(10, "home") == pytest.approx(one.breaker(10, "away"))
        assert one.chance() == pytest.approx(1 - Match(away, home).chance())


FORMATS = {
    "best of three": TENNIS_RULES,
    "best of five, ten in the last": tennis(5, final=10),
    "played out": tennis(3, final=None),
    "doubles": tennis(3, decider=10, no_ad=True),
    "late tiebreak": tennis(3, final=7, final_at=12),
}


def points(rules, home, away, rng, state, at=0):
    """Play on from a state by the rules alone, a point at a time."""
    event = EventKey("tennis", "toy", "2027", "m")
    sequence = state.sequence
    while not rules.terminal(state):
        server = state.possession or rng.choice(("home", "away"))
        p = home if server == "home" else 1 - away
        side = "home" if rng.random() < p else "away"
        period = state.period if state.phase == "live" else state.period + 1
        sequence += 1
        state = rules.apply(
            state,
            Action(event, sequence, "score", side=side, points=1, period=period,
                   detail={"possession": server}),
        )  # fmt: skip
        yield state


@pytest.mark.parametrize("name", FORMATS)
def test_a_match_s_chance_is_the_one_the_rules_play_out(name):
    """The exact figure against matches played point by point through the event rules."""
    rules, rng, home, away = FORMATS[name], random.Random(name), 0.64, 0.6
    exact = Match(home, away, rules)
    n, won, middle = 700, 0, []
    for _ in range(n):
        states = list(points(rules, home, away, rng, rules.initial()))
        won += states[-1].home > states[-1].away
        middle.append(rng.choice(states[:-1]))
    p = exact.chance()
    assert abs(won / n - p) < 4 * (p * (1 - p) / n) ** 0.5
    # From any score on the way, the chance is the mean of the two it can become.
    event = EventKey("tennis", "toy", "2027", "m")
    for state in middle:
        server = state.possession
        period = state.period if state.phase == "live" else state.period + 1
        nexts = {
            side: exact.chance(
                rules.apply(
                    state,
                    Action(event, state.sequence + 1, "score", side=side, points=1, period=period,
                           detail={"possession": server}),
                )
            )
            for side in ("home", "away")
        }  # fmt: skip
        q = home if server == "home" else 1 - away
        assert exact.chance(state) == pytest.approx(
            q * nexts["home"] + (1 - q) * nexts["away"], abs=1e-12
        )
        assert nexts["home"] > nexts["away"]


def test_a_server_nobody_named_is_either_one():
    event = EventKey("tennis", "toy", "2027", "m")
    state = TENNIS_RULES.initial()
    for i in range(4):
        state = TENNIS_RULES.apply(
            state, Action(event, i + 1, "score", side="home", points=1, period=1)
        )
    assert state.possession is None and state.periods == ((1, 0),)
    match = Match(0.7, 0.6)
    known = [match.chance(replace(state, possession=s)) for s in ("home", "away")]
    assert known[0] != pytest.approx(known[1])
    assert match.chance(state) == pytest.approx(sum(known) / 2)


def test_a_match_that_ended_early_has_its_winner():
    event = EventKey("tennis", "toy", "2027", "m")
    out = lambda reason: TENNIS_RULES.apply(  # noqa: E731
        TENNIS_RULES.initial(),
        Action(event, 1, "end", side="home", detail={"reason": reason}),
    )
    assert Match(0.6, 0.6).chance(out("retired")) == 0.0
    with pytest.raises(Unsupported, match="walkover"):
        Match(0.6, 0.6).chance(out("walkover"))
    with pytest.raises(ValueError):
        Match(1.0, 0.5)


def drawn(players, seeds_on=0):
    """A legal draw for a number of players, its seeds on the first lines the rules allow."""
    size, many, byes = SIZES[players]
    spots = [line for group in LINES[size].values() for line in group]
    lines: list = [""] * size
    seeds = [f"s{n:02}" for n in range(1, many + 1)]
    for seed, line in zip(seeds, spots, strict=True):
        lines[line - 1] = seed
    for line in spots[:byes]:
        lines[line - 2 if line % 2 == 0 else line] = None
    rest = iter(f"p{n:03}" for n in range(200))
    return [next(rest) if x == "" else x for x in lines], seeds


@pytest.mark.parametrize("players", SIZES)
def test_the_tours_draws_have_their_seeds_and_byes_where_the_rules_put_them(players):
    lines, seeds = drawn(players)
    assert check_draw(lines, seeds) == []
    rules = tour_draw("toy", 2027, lines, seeds)
    assert len(rules.teams) == players and len(rules.bracket.ties) == len(lines) - 1
    assert rules.bracket.rounds[-3:] == ("quarterfinals", "semifinals", "final")
    # The first two seeds can only meet in the final.
    future = freeze(rules, [], NOON).simulate(
        60, seed=1, provider=Matrix({}, neutral={}, default=0.5)
    )
    for name in rules.bracket.rounds[:-1]:
        assert future.matchup("s01", "s02", round=name).chance.probability == 0
    one, two = lines.index(seeds[0]), lines.index(seeds[2])
    lines[one], lines[two] = lines[two], lines[one]
    assert any("seed 1 is on line" in x for x in check_draw(lines, seeds))
    with pytest.raises(ValueError, match="breaks the tour's rules"):
        tour_draw("toy", 2027, lines, seeds)


def test_a_draw_that_breaks_a_rule_says_which():
    lines, seeds = drawn(28)
    moved = list(lines)
    moved[1], moved[6] = moved[6], None
    said = check_draw(moved, seeds)
    assert any("seed 1 lacks a bye" in x for x in said)
    assert any("seed 5 has a bye" in x for x in said)
    assert "players is no size" in check_draw(lines[:-1], seeds)[-1]
    assert "are seeded" in check_draw(lines, seeds[:-1])[0]
    assert any("seed 1 is not in the draw" in x for x in check_draw(lines, ["x", *seeds[1:]]))
    twice = list(lines)
    twice[2] = twice[3]
    assert "a player is on two lines" in check_draw(twice, seeds)


def test_byes_walkovers_and_retirements_send_the_other_on():
    held = synthetic.draw()
    future = held.simulate(300, seed=2)
    path = future.path(0)
    how = {s.tie: (s.how, s.winner, s.length, s.observed) for s in path.series if s.how}
    assert how["round_of_32 1"] == ("bye", "seed-1", 0, 0)
    assert how["round_of_32 6"] == ("walkover", "player-15", 1, 1)
    assert how["round_of_32 7"][0] == "retired"
    assert "(walkover)" in str(path) and "goes through" in str(path)
    for team, way in (("seed-1", 1.0), ("player-14", 0.0), ("player-15", 1.0)):
        event = future.team(team).reaches("round_of_16")
        assert future.probability(event) == way
    assert len(path.series) == 31 and path.champion in held.competition.ids
    # Exactly: in a small draw, the product of the chances along each way through it.
    ids = ("A", "B", "C")
    small = Competition(
        sport="tennis", key="toy", season="2027", version="t.1",
        teams=tuple(Team(t) for t in ids), bracket=knockout(["A", None, "B", "C"]),
    )  # fmt: skip
    p = {("A", "B"): 0.6, ("A", "C"): 0.7, ("B", "C"): 0.55}
    both = {**p, **{(b, a): 1 - v for (a, b), v in p.items()}}
    exact = freeze(small, [], NOON).simulate(exact=True, provider=Matrix({}, neutral=both))
    odds = {t: c.probability for t, c in exact.championship_odds().items()}
    assert odds == pytest.approx({"A": 0.55 * 0.6 + 0.45 * 0.7, "B": 0.55 * 0.4, "C": 0.45 * 0.3})


def test_results_that_end_early():
    assert Result(-1, 1, 0, how="retired").turned() == Result(1, 0, 1, how="retired")
    assert Result(1).to_dict() == {"winner": 1, "home": None, "away": None}
    assert Result(1, how="walkover").to_dict()["how"] == "walkover"
    for bad in (
        dict(winner=1, how="tired"), dict(winner=0, how="retired"),
        dict(winner=1, home=1, away=0, how="walkover"), dict(winner=-1, home=1, away=0),
    ):  # fmt: skip
        with pytest.raises(ValueError):
            Result(**bad)


def test_withdrawing_from_a_draw_and_forcing_one_of_its_matches():
    held = synthetic.draw()
    before = held.simulate(500, seed=4)
    gone = held.scenario(withdrawn=["seed-2"])
    after = gone.simulate(500, seed=4)
    assert gone.id != held.id and after.probability(after.team("seed-2").champion) == 0
    (last,) = [s for s in after.path(0).series if s.tie == "round_of_16 8"]
    assert last.how == "walkover" and last.winner != "seed-2"
    assert [s.tie for s in after.path(0).series if s.how == "walkover"] == [
        "round_of_32 6", "round_of_16 8",
    ]  # fmt: skip
    # A match that is listed is the other side's, wherever it is shown.
    out = held.scenario(withdrawn=["player-24"]).simulate(50, seed=4)
    for f in held.fixtures:
        if f.status == "upcoming" and None not in f.sides:
            was, now = (x.plan.ends(f.id).wins() for x in (before, out))
            assert 0 < was < 1
            assert now == ((f.away == "player-24") if f.id == "match-13" else was)
    # Nothing else of the first rounds moves.
    ties = [t.key for t in held.competition.bracket.ties].index("round_of_16 7")
    assert (before._held["winner"][:, : ties + 1] == after._held["winner"][:, : ties + 1]).all()
    put = held.scenario(force={"match-13": "player-24"}).simulate(500, seed=4)
    assert put.probability(put.team("player-24").reaches("round_of_16")) == 1
    assert put.path(0).series[12].observed == 0
    with pytest.raises(Unsupported, match="already out"):
        held.scenario(withdrawn=["player-14"])
    with pytest.raises(Unsupported, match="drawn knockout"):
        synthetic.league().scenario(withdrawn=["pelham"])
    with pytest.raises(Unsupported, match="settled"):
        held.scenario(force={"match-02": "player-10"})
    both = held.scenario(withdrawn=["player-24", "seed-8"])
    with pytest.raises(Unsupported, match="nobody goes through"):
        both.simulate(10)


def test_a_walkover_counts_as_a_match_won_and_a_bye_as_none():
    future = synthetic.draw().simulate(200, seed=4)
    for team, games in (("player-15", 1), ("seed-1", 0)):
        held = future.team(team)
        assert held.games_in("round_of_32").mean() == pytest.approx(games)
        assert held.games_won_in("round_of_32").mean() == pytest.approx(games)
    gone = synthetic.draw().scenario(withdrawn=["seed-2"]).simulate(200, seed=4)
    met = gone.path(0).series
    (other,) = [s.winner for s in met if s.tie == "round_of_16 8"]
    here = gone.probability(gone.team(other).reaches("round_of_16"))
    assert gone.team(other).games_won_in("round_of_16").mean() == pytest.approx(here)


def test_strengths_drawn_for_each_season_never_beat_a_walkover():
    from statseye.engine.season import Strengths

    rules = synthetic.draw().competition
    given = Strengths(
        dict.fromkeys(rules.ids, 0.0), home=0, sd=1, error=dict.fromkeys(rules.ids, 50.0)
    )
    future = synthetic.draw().scenario(withdrawn=["seed-1"]).simulate(300, seed=1, provider=given)
    assert future.probability(future.team("seed-1").reaches("quarterfinals")) == 0


def test_serves_give_a_match_by_its_format():
    given = Serves({"A": 0.05, "B": 0.0}, {"A": 0.01, "B": 0.02}, base=0.62)
    match = given.match("A", "B")
    assert match.on == pytest.approx({"home": 0.65, "away": 0.61})
    law = given.law(Matchup("A", "B", "knockout", neutral=True))
    assert law.wins() == pytest.approx(match.chance())
    longer = Serves({"A": 0.05, "B": 0.0}, {"A": 0.01, "B": 0.02}, base=0.62, rules=tennis(5))
    assert longer.law(Matchup("A", "B", "knockout")).wins() > law.wins() and longer.id != given.id
    with pytest.raises(Unsupported, match="nothing is given"):
        given.law(Matchup("A", "Z", "knockout"))
    with pytest.raises(ValueError):
        Serves({"A": 0}, {}, base=0.6)


def test_both_kinds_of_competition_make_a_report(tmp_path):
    league = synthetic.league().simulate(200, seed=1)
    body = explain(league, focus="pelham", target="place:relegated")
    assert body["competition"]["places"] == {"champion": [1], "relegated": [18, 19, 20]}
    assert body["looks"][0]["chances"]["pelham"]["place:relegated"]["p"] > 0.2
    assert set(body["looks"][0]["leverage"]["pelham"]) == {"champion", "place:relegated"}
    files = save(body, tmp_path / "league")
    assert "place:relegated" in files["standings.csv"].read_text().splitlines()[0]
    draw = synthetic.draw().simulate(200, seed=1)
    body = explain(
        draw, scenario=synthetic.draw().scenario(withdrawn=["seed-1"]).simulate(200, seed=1)
    )
    assert not body["competition"]["ranked"] and body["looks"][0]["now"] is None
    save(body, tmp_path / "draw")
    assert json.loads((tmp_path / "draw" / "season.json").read_text())["id"] == body["id"]


def test_a_calendar_has_everyone_play_everyone_home_and_away():
    ids = [f"t{n}" for n in range(8)]
    made = synthetic.rounds(ids)
    assert len(made) == 14 and all(len({t for g in r for t in g}) == 8 for r in made)
    assert Counter(g for r in made for g in r) == Counter(
        (a, b) for a in ids for b in ids if a != b
    )
    with pytest.raises(ValueError):
        synthetic.rounds(ids[:-1])


def test_a_league_declared_before_places_existed_keeps_its_identity():
    plain = Ranking(order="pct", two=("margin",), many=("margin",))
    assert "last" not in plain.to_dict()
    assert Law.of(Result(1, 1, 0)).margin.tolist() == [1]
