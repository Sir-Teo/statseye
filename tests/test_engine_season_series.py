"""Which game of a series a listed game is, by its own number, against series counted by hand."""

from dataclasses import replace
from datetime import timedelta
from itertools import combinations, product

import pytest

pytest.importorskip("numpy")

from statseye.engine.future import Unsupported
from statseye.engine.season import (
    Bracket,
    Entrant,
    Result,
    Strengths,
    Tie,
    Winner,
    synthetic,
)
from statseye.engine.season.ask import World, ask
from statseye.engine.season.bracket import Loser
from statseye.engine.season.final import _so_far
from statseye.engine.season.providers import phi
from statseye.engine.season.simulate import Unplaced
from statseye.engine.season.snapshot import Fixture
from statseye.engine.season.story import Attacks, tell
from statseye.engine.trajectory import Attack

DAY = timedelta(days=1)
RATING = {"alder-bay": 4.0, "brinmouth": 2.0, "corran": 0.0, "dunmere": -3.0}
A, B = "alder-bay", "dunmere"
GIVEN = Strengths(RATING, home=2.5, sd=12)
OWN = {"A": phi(9.5 / 12), "B": phi(4.5 / 12)}
"""The first side's chance at home and away."""
START = max(f.starts for f in synthetic.four().fixtures)


def season(hosts="ABA", listed=None, over=0, **how):
    """The table over, the first against the last with ``listed`` games of their series, and the
    cutoff after so many of them. ``how`` changes a game: ``g2={"status": "postponed"}``."""
    held = synthetic.four()
    points = dict(zip(RATING, (120, 110, 100, 90), strict=True))
    fixtures = [
        replace(f, status="settled", result=Result.score(points[f.home], points[f.away]))
        for f in held.fixtures
    ]
    for g, host in enumerate(hosts[:listed], 1):
        home, away = (A, B) if host == "A" else (B, A)
        f = Fixture(f"g{g}", "playoffs", home, away, "upcoming", starts=START + 2 * g * DAY)
        fixtures.append(replace(f, **how.get(f"g{g}", {})))
    bracket = held.competition.bracket
    ties = replace(bracket.ties[0], hosts=hosts), *bracket.ties[1:]
    rules = replace(held.competition, bracket=replace(bracket, ties=ties))
    cutoff = START + (2 * over + 1) * DAY
    return replace(held, competition=rules, fixtures=tuple(fixtures), cutoff=cutoff)


def won(by):
    return {"status": "settled", "result": Result(1 if by == "home" else -1)}


def by_hand(hosts, known):
    """The first side's chance of the series, and of winning and of losing each game of it."""
    through, wins, loses = 0.0, [0.0] * len(hosts), [0.0] * len(hosts)
    for ways in product((1, 0), repeat=len(hosts)):
        share, score = 1.0, [0, 0]
        for g, (host, way) in enumerate(zip(hosts, ways, strict=True), 1):
            p = known.get(g, OWN[host])
            share *= p if way else 1 - p
        for g, way in enumerate(ways):
            if max(score) <= len(hosts) // 2:
                score[1 - way] += 1
                (wins if way else loses)[g] += share
        through += share * (score[0] > score[1])
    return through, wins, loses


def agrees(future, hosts, known):
    through, wins, loses = by_hand(hosts, known)
    assert future.probability(future.team(A).reaches("final")) == pytest.approx(through, abs=1e-12)
    for g in range(1, len(hosts) + 1):
        for team, share in ((A, wins), (B, loses)):
            assert future.probability(future.wins_fixture(f"g{g}", team)) == pytest.approx(
                share[g - 1], abs=1e-12
            ), (g, team)


@pytest.mark.parametrize("hosts", ["ABA", "ABBAB"])
def test_a_result_put_into_any_games_of_a_series_is_of_those_games(hosts):
    made, tried = season(hosts), 0
    for n in range(1, len(hosts) // 2 + 1):
        for games in combinations(range(1, len(hosts) + 1), n):
            for ways in product((1, 0), repeat=n):
                known = dict(zip(games, ways, strict=True))
                force = {f"g{g}": A if way else B for g, way in known.items()}
                agrees(
                    made.scenario(force=force).simulate(exact=True, provider=GIVEN), hosts, known
                )
                tried += 1
    assert tried == (6 if hosts == "ABA" else 50)


def test_a_seven_game_series_with_games_three_and_four_put_in():
    hosts = "AABBABA"
    made = season(hosts)
    for known in ({3: 0}, {4: 0}, {3: 0, 4: 0}, {6: 1}, {1: 1, 5: 0, 7: 0}):
        force = {f"g{g}": A if way else B for g, way in known.items()}
        agrees(made.scenario(force=force).simulate(exact=True, provider=GIVEN), hosts, known)


def test_a_settled_game_after_one_not_heard_of_is_the_second():
    made = season(over=2, g1={"status": "unresolved"}, g2=won("home"))
    agrees(made.simulate(exact=True, provider=GIVEN, play=["g1"]), "ABA", {2: 0})
    path = made.simulate(5, provider=GIVEN, play=["g1"]).path(0)
    assert path.series[0].observed == 1 and path.series[0].games[1] == (B, A, B)


def test_a_game_under_way_after_one_not_heard_of_is_the_second():
    made = season(over=2, g1={"status": "unresolved"}, g2={"status": "in_progress"})
    future = made.simulate(exact=True, provider=GIVEN, play=["g1"], live={"g2": 0.9})
    agrees(future, "ABA", {2: pytest.approx(0.1).expected})


def test_a_path_and_the_postseason_have_the_game_where_it_was_put():
    future = season().scenario(force={"g2": B}).simulate(200, seed=3, provider=GIVEN)
    first = set()
    for draw in range(40):
        series = future.path(draw).series[0]
        assert series.games[1] == (B, A, B) and series.observed == 0
        first.add(series.games[0][2])
    assert first == {A, B}
    (tie,) = (t for t in future.pairings("semifinals", 5) if t["tie"] == "1-4")
    assert _so_far(future, tie)["so_far"] == {"a": 0, "b": 1, "under_way": 0}


def test_asked_in_words_the_game_put_in_is_the_game_named():
    world = World(future=season().simulate(4000, seed=1, provider=GIVEN))
    said = lambda what: ask(world, f"chance of {what} if g2 = {B}").rows[0]  # noqa: E731
    assert said(f"beats({B}, g2)")["value"] == 1
    for what, p in (
        (f"beats({B}, g1)", 1 - OWN["A"]),
        (f"reaches({A}, final)", by_hand("ABA", {2: 0})[0]),
    ):
        assert abs(said(what)["value"] - p) < 4.5 * (p * (1 - p) / 4000) ** 0.5


def test_few_seasons_do_not_refuse_a_game_they_did_not_come_to():
    """Its series may end before it. That is no fault of the game, or of the bracket."""
    made, met = season().scenario(force={"g3": B}), set()
    for seed in range(40):
        future = made.simulate(1, seed=seed, provider=GIVEN)
        met.add(future.path(0).series[0].length)
    assert met == {2, 3}


def test_a_game_put_in_between_two_who_may_still_meet_is_kept():
    late = Fixture("f1", "playoffs", "brinmouth", A, "upcoming", starts=START + 20 * DAY)
    made = season()
    made = replace(made, fixtures=(*made.fixtures, late)).scenario(force={"f1": A})
    seen = set()
    for seed in range(20):
        future = made.simulate(1, seed=seed, provider=GIVEN)
        seen.add(future.probability(future.plays_fixture("f1")))
    assert seen == {0, 1}
    # Once one of them is out they cannot meet.
    out = replace(made, fixtures=tuple(
        replace(f, status="settled", result=Result(1 if f.home == B else -1))
        if f.id in ("g1", "g2") else f for f in made.fixtures), cutoff=START + 5 * DAY)  # fmt: skip
    with pytest.raises(Unplaced, match="f1 of playoffs, .* has no place in the bracket") as why:
        out.simulate(50, provider=GIVEN)
    assert "over before it" not in str(why.value) and why.value.games == ("f1",)


def test_a_game_after_a_series_is_surely_over_is_refused_with_the_reason():
    force = {"g1": A, "g2": A, "g3": B}
    for how in ({"exact": True}, {"draws": 5}):
        with pytest.raises(Unplaced, match="their series is over before it") as why:
            season().scenario(force=force).simulate(provider=GIVEN, **how)
        assert why.value.games == ("g3",)
    # Also where it was really played: the records do not fit the rules.
    made = season(over=3, g1=won("home"), g2=won("away"), g3=won("away"))
    with pytest.raises(Unplaced, match="g3 of playoffs, .* is over before it"):
        made.simulate(5, provider=GIVEN)


def test_a_game_called_off_has_no_number_and_a_postponed_one_waits():
    made = season("AABBABA", g2={"status": "canceled"}).scenario(force={"g3": A})
    future = made.simulate(exact=True, provider=GIVEN)
    assert future.plan.played == {("playoffs", frozenset((A, B))): {1: ("g3", 3, 0.0)}}
    # What was really played came before one still to be played, whatever its first date.
    made = season(over=2, g1={"status": "postponed"}, g2=won("home"))
    future = made.simulate(exact=True, provider=GIVEN)
    assert [f.id for f in future.plan.series["playoffs", frozenset((A, B))]] == ["g2", "g1", "g3"]
    assert list(*future.plan.played.values()) == [0]
    # So did one whose time nobody gave.
    made = season(over=1, g1=won("home") | {"starts": None})
    agrees(made.simulate(exact=True, provider=GIVEN), "ABA", {1: 1})


@pytest.mark.parametrize(
    ("how", "put", "why"),
    [
        ({"g1": {"status": "postponed"}}, "g2", "g1 is postponed"),
        ({"g2": {"status": "postponed"}}, "g2", "g2 is postponed"),
        ({"g2": {"starts": None}, "g3": {"starts": None}}, "g2", "neither has a time"),
        ({"g3": {"starts": START + 4 * DAY}}, "g2", "both have one time"),
    ],
)
def test_a_game_whose_place_in_its_series_is_not_known_is_refused(how, put, why):
    made = season(**how)
    made.simulate(exact=True, provider=GIVEN)  # Nothing hangs on it until a result is put in.
    with pytest.raises(Unsupported, match=f"which game of its series {put} is: .*{why}"):
        made.scenario(force={put: B}).simulate(10, provider=GIVEN)


def test_a_new_date_for_a_postponed_game_says_which_it_is():
    made = season(g1={"status": "postponed"})
    for day, known in ((3, {2: 0}), (5, {1: 0})):
        moved = made.scenario(force={"g2": B}, move={"g1": START + day * DAY})
        future = moved.simulate(exact=True, provider=GIVEN)
        through = future.probability(future.team(A).reaches("final"))
        assert through == pytest.approx(by_hand("ABA", known)[0], abs=1e-12)


def test_an_order_that_is_not_known_matters_only_where_the_order_does():
    loose = {"g2": {"starts": None}, "g3": {"starts": None}}
    made = season(**loose)
    agrees(made.scenario(force={"g1": B}).simulate(exact=True, provider=GIVEN), "ABA", {1: 0})
    both = made.scenario(force={"g2": B, "g3": B}).simulate(exact=True, provider=GIVEN)
    assert both.probability(both.team(B).reaches("final")) == 1
    with pytest.raises(Unsupported, match="neither has a time"):
        made.scenario(force={"g2": A, "g3": B}).simulate(exact=True, provider=GIVEN)
    # One without a time comes after those that have one, as wherever a game is asked about.
    made = season(g3={"starts": None})
    agrees(made.scenario(force={"g2": B}).simulate(exact=True, provider=GIVEN), "ABA", {2: 0})
    agrees(made.scenario(force={"g3": A}).simulate(exact=True, provider=GIVEN), "ABA", {3: 1})


def test_two_who_can_meet_twice_in_one_stage_are_refused_once_they_have_played():
    ties = lambda stage: Bracket((  # noqa: E731
        Tie("top", "first", Entrant(A), Entrant(B), stage="late"),
        Tie("low", "second", Loser("top"), Entrant("corran"), stage="late"),
        Tie("last", "last", Winner("top"), Winner("low"), stage=stage),
    ), ("first", "second", "last"), "first")  # fmt: skip
    held = synthetic.draw()
    teams = tuple(t for t in synthetic.four().competition.teams if t.id != "brinmouth")
    one = Fixture("m1", "late", A, B, "settled", starts=START, result=Result(1))
    made = lambda stage: replace(  # noqa: E731
        held, competition=replace(held.competition, teams=teams, bracket=ties(stage)),
        fixtures=(one,), cutoff=START + DAY, provider=None, rosters={})  # fmt: skip
    with pytest.raises(Unsupported, match="which tie m1 of late, .* the two can meet twice"):
        made("late").simulate(exact=True, provider=GIVEN)
    future = made("end").simulate(exact=True, provider=GIVEN)
    # Its own first result, and then the last tie on neutral ground against whoever comes.
    p, low = phi(7 / 12), phi(-3 / 12)
    want = low * p + (1 - low) * phi(4 / 12)
    assert future.probability(future.team(A).champion) == pytest.approx(want, abs=1e-12)


@pytest.mark.parametrize("game", ["g1", "g2", "g3", "g4", "g5"])
@pytest.mark.parametrize("way", ["dated", "undated", "elsewhere"])
def test_a_story_tells_each_listed_game_as_its_own_number(game, way):
    """And its actions alone lead to the same season, where the game was come to or not."""
    ids = synthetic.four().competition.ids
    provider = Attacks({t: Attack(0.38, 0.12, 0.13) for t in ids}, home=0.015)
    how = {g: {"status": "conditional"} for g in ("g4", "g5")}
    if way == "undated":  # The last alone, so the order is still known.
        how["g5"]["starts"] = None
    if way == "elsewhere":  # Listed where the rules would not have it.
        how["g3"] = {"home": A, "away": B}
    made = season("ABBAB", **how).scenario(force={game: B})
    lengths = set()
    for draw in range(6):
        path = made.simulate(6, seed=2, provider=provider).path(draw)
        story, series = tell(path), path.series[0]
        assert story.check() == []
        told = [t for t in story.games if {t.home, t.away} == {A, B} and "final" not in t.slot]
        assert len(told) == series.length
        for n, t in enumerate(told, 1):
            assert t.fixture == f"g{n}" or t.slot == f"1-4 | game {n}"
        assert (game in [t.fixture for t in told]) == (int(game[1]) <= series.length)
        for t, (*_, winner) in zip(told, series.games, strict=True):
            f = story.season.fixture(t.slot)
            assert (f.home if f.result.winner == 1 else f.away) == winner
        lengths.add(series.length)
    assert len(lengths) > 1


def test_a_game_put_off_is_still_after_those_that_were_to_come_before_it():
    made = season(g3={"status": "postponed"})
    for known in ({1: 0}, {2: 1}, {1: 0, 2: 1}, {1: 1, 3: 0}):
        force = {f"g{g}": A if way else B for g, way in known.items()}
        agrees(made.scenario(force=force).simulate(exact=True, provider=GIVEN), "ABA", known)
    # Two put off may change places.
    made = season(g2={"status": "postponed"}, g3={"status": "postponed"})
    agrees(made.scenario(force={"g1": B}).simulate(exact=True, provider=GIVEN), "ABA", {1: 0})
    with pytest.raises(Unsupported, match="game of its series g3 is"):
        made.scenario(force={"g3": B}).simulate(10, provider=GIVEN)


@pytest.mark.parametrize("sides", [(A, None), (None, B)])
def test_a_game_over_that_does_not_say_between_whom_is_not_passed_over(sides):
    made = season(over=1, g1=won("home"))
    stray = Fixture("x1", "playoffs", *sides, "settled", starts=START + DAY, result=Result(1))
    with pytest.raises(Unsupported, match="x1 of a later round .* does not say between whom"):
        replace(made, fixtures=(*made.fixtures, stray)).simulate(10, provider=GIVEN)


def test_the_score_so_far_leaves_out_a_game_that_may_not_be_played():
    def told(future):
        (tie,) = (t for t in future.pairings("semifinals", 5) if t["tie"] == "1-4")
        return _so_far(future, tie)["so_far"]

    made = season(over=1, g1=won("home"))
    third = made.scenario(force={"g3": B})
    assert told(third.simulate(200, provider=GIVEN)) == {"a": 1, "b": 0, "under_way": 0}
    # With the second put in as well there is sure to be a third.
    third = made.scenario(force={"g2": B, "g3": B})
    assert told(third.simulate(200, provider=GIVEN)) == {"a": 1, "b": 2, "under_way": 0}


def test_more_seasons_of_a_sample_are_refused_as_the_whole_would_be():
    """A few may not come to the second meeting that makes a result unclear."""
    ties = Bracket((
        Tie("top", "first", Entrant(A), Entrant(B), stage="late"),
        Tie("low", "second", Loser("top"), Entrant("corran"), stage="late"),
        Tie("last", "last", Winner("top"), Winner("low"), stage="late"),
    ), ("first", "second", "last"), "first")  # fmt: skip
    held = synthetic.draw()
    teams = tuple(t for t in synthetic.four().competition.teams if t.id != "brinmouth")
    one = Fixture("m1", "late", A, B, "settled", starts=START, result=Result(1))
    made = replace(
        held, competition=replace(held.competition, teams=teams, bracket=ties), fixtures=(one,),
        cutoff=START + DAY, provider=None, rosters={})  # fmt: skip
    few = made.simulate(1, seed=0, provider=GIVEN)
    assert few.path(0).series[1].winner == "corran"
    for ask_more in (lambda: made.simulate(200, provider=GIVEN), lambda: few.extend(200)):
        with pytest.raises(Unsupported, match="the two can meet twice"):
            ask_more()
