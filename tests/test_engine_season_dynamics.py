"""Strengths that move during a season: what the simulator does with a pace, and how a pace is
chosen and judged without the season it is judged in. Nothing here is fitted to a real season."""

import json
from math import sqrt

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_engine_season_reach import ends, four, made, two
from test_engine_season_simulation import (
    BEST_OF_SEVEN,
    DAY,
    TEAMS,
    D,
    columns,
    league,
    same,
    semis,
    toy,
)

from statseye.engine.season import __main__ as command
from statseye.engine.season import dynamics as module
from statseye.engine.season import places, reach, replays, yardstick
from statseye.engine.season.competition import Competition, Team
from statseye.engine.season.dynamics import (
    DOUBT,
    FILTER,
    FROZEN,
    LEARNED,
    MOVING,
    STEPS,
    chosen,
    judged,
    name,
)
from statseye.engine.season.providers import Matchup, Strengths
from statseye.engine.season.simulate import Plan, _Run
from statseye.engine.season.snapshot import Listing, freeze

assert four and two and made and ends
RATING = {"ANT": 4, "BEE": 1, "CAT": -1, "DOG": -4}


def given(pace=None, error=3, **more):
    return Strengths(RATING, home=2, sd=12, error=dict.fromkeys(TEAMS, error), pace=pace, **more)


# The provider.


def test_a_forecast_without_a_pace_is_named_as_it_always_was():
    plain, moving = given().to_dict(), given(1.5).to_dict()
    assert "pace" not in plain and moving == plain | {"pace": 1.5}
    assert given().id == given(None).id != given(1.5).id != given(0.0).id
    assert "stays as it is for the rest of the season" in given().assumptions[0]
    assert "moves by a step of its own" in given(1.5).assumptions[0]
    assert "no result moves it" in given(1.5).assumptions[0]
    for wrong, why in (
        (-0.1, "not below zero"),
        (float("nan"), "finite"),
        (float("inf"), "finite"),
    ):
        with pytest.raises(ValueError, match=why):
            given(wrong)
    with pytest.raises(ValueError, match="Give an error too"):
        Strengths(RATING, home=2, sd=12, pace=1.0)
    # The chance of a team's next game is the rating's own, whatever the pace.
    ask = Matchup("ANT", "BEE", "regular")
    assert given(2.0).chance(ask) == given().chance(ask)


# The simulator.


def test_no_pace_and_a_pace_of_nothing_play_the_very_same_seasons():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    plain = season.simulate(800, seed=9, provider=given())
    assert same(plain, season.simulate(800, seed=9, provider=given(0.0)))
    assert not same(plain, season.simulate(800, seed=9, provider=given(6.0)))


def test_the_same_draw_however_it_is_reached_with_a_pace():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    whole = season.simulate(1000, seed=9, provider=given(4.0))
    for how in (dict(batch=1), dict(batch=7), dict(batch=333, workers=4), dict(batch=999)):
        assert same(whole, season.simulate(1000, seed=9, provider=given(4.0), **how)), how
    assert same(whole, season.simulate(130, seed=9, provider=given(4.0)), 130)


def test_each_teams_next_game_is_played_as_without_a_pace_and_later_ones_are_not():
    season = league()
    plan = Plan(season, given(), 9)
    fast = Plan(season, given(40.0), 9)
    first = {t: turns[0] for t, turns in fast.turns.items()}
    # A game that is the next one of both its sides. The schedule has one at least.
    both = [f.id for f in fast.games if first[f.home] == f.id == first[f.away]]
    late = [f.id for f in fast.games if first[f.home] != f.id and first[f.away] != f.id]
    assert both and late
    one, other = _Run(plan, 0, 4000, False), _Run(fast, 0, 4000, False)
    for k, f in enumerate(fast.games):
        was, now = one.game(k)[0], other.game(k)[0]
        if f.id in both:
            assert np.array_equal(was, now), f.id
        if f.id in late:
            assert (was != now).mean() > 0.2, f.id


def test_a_team_plays_its_games_in_the_order_of_their_times_and_not_of_their_names():
    rules = Competition("basketball", "duel", "1", "1", (Team("A"), Team("B")), games=4)
    order = ("g3", "g1", "g4", "g2")  # By time. By name it would be g1 to g4.
    listings = [Listing(source="m", id=id, home="A", away="B", starts=D + (i + 1) * DAY)
                for i, id in enumerate(order)]  # fmt: skip
    plan = Plan(freeze(rules, listings, D), Strengths(
        {"A": 0, "B": 0}, home=0, sd=12, error={"A": 0, "B": 0}, pace=3.0), 5)  # fmt: skip
    assert plan.turns == {"A": order, "B": order} and plan.pace == 3.0
    run = _Run(plan, 0, 20_000, False)
    path = run.path("A")
    assert path.shape == (20_000, 5) and not path[:, 0].any()
    # A step after each game: so far moved by the k-th game is k steps of the pace.
    for k in range(5):
        assert path[:, k].std() == pytest.approx(3.0 * sqrt(k), rel=0.05)
    assert np.array_equal(run.moved("A", "g3"), path[:, 0])
    assert np.array_equal(run.moved("A", "g2"), path[:, 3])
    # The two sides move apart from each other, each by steps of its own.
    assert abs(np.corrcoef(path[:, 4], run.path("B")[:, 4])[0, 1]) < 0.03
    # A step is named by the team and the game before it, and by nothing else: with a game
    # fewer listed, the others are as they were.
    fewer = Plan(freeze(rules, listings[:3], D), plan.provider, 5, partial=True)
    assert np.array_equal(_Run(fewer, 0, 20_000, False).path("A"), path[:, :4])


def test_the_knockout_rounds_are_played_with_the_strengths_the_table_ended_with():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    still, moving = Plan(season, given(), 9), Plan(season, given(5.0), 9)
    one, other = _Run(still, 0, 500, False), _Run(moving, 0, 500, False)
    assert one.ended is one.strengths
    last = np.stack([other.path(t)[:, -1] for t in moving.teams], axis=1)
    assert np.allclose(other.ended, other.strengths + last) and np.abs(last).mean() > 1
    assert np.array_equal(one.strengths, other.strengths)  # What is drawn first is the same.


def test_the_knockout_rounds_differ_from_those_played_with_the_strengths_first_drawn(monkeypatch):
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    moving = columns(season.simulate(600, seed=9, provider=given(30.0)))
    monkeypatch.setattr(_Run, "ended", property(lambda self: self.strengths))
    still = columns(season.simulate(600, seed=9, provider=given(30.0)))
    # The table is the same, game for game. Who wins the rounds after it is not.
    assert np.array_equal(moving[7], still[7]) and np.array_equal(moving[0], still[0])
    assert (moving[5] != still[5]).mean() > 0.05


def test_strengths_that_move_spread_a_teams_wins_and_leave_their_middle():
    rules = Competition("basketball", "duel", "1", "1", (Team("A"), Team("B")), games=40)
    listings = [Listing(source="m", id=f"g{i:02}", home="AB"[i % 2], away="BA"[i % 2],
                        starts=D + (i + 1) * DAY) for i in range(40)]  # fmt: skip
    season = freeze(rules, listings, D)

    def wins(pace):
        level = Strengths({"A": 0, "B": 0}, home=0, sd=12, error={"A": 0, "B": 0}, pace=pace)
        future = season.simulate(20_000, seed=3, provider=level)
        told = future.distribution(future.team("A").wins)
        mean = float(np.dot(told.values, told.probabilities))
        return mean, float(np.dot((np.asarray(told.values) - mean) ** 2, told.probabilities))

    (m0, v0), (m1, v1), (m2, v2) = wins(None), wins(1.0), wins(3.0)
    assert v0 == pytest.approx(10.0, rel=0.05)  # Forty even games by themselves.
    assert v0 < v1 < v2 and v2 > 2 * v0
    assert all(abs(m - 20) < 0.25 for m in (m0, m1, m2))


# Choosing a pace, and judging it.


def row(season, scores, came=5, left=30, at="2026-01-01T00:00:00Z", team="x"):
    """A range of wins with the score each way of forecasting got for it."""
    tried = {k: {"mean": 5.0, "low": 3.0, "high": 7.0, "mass": 0.8, "score": float(v)}
             for k, v in scores.items()}  # fmt: skip
    return {"season": season, "at": at, "team": team, "left": left, "came": came, "said": tried}


def scores(frozen, *by_pace):
    return {FROZEN: frozen} | {name(s): v for s, v in zip(STEPS, by_pace, strict=True)}


def test_the_steps_are_the_plans_and_the_filters_own_pace_is_one_of_them():
    assert STEPS == (0.0, 0.5, 1.0, 1.5, 2.0, 2.5) and module.OWN in STEPS
    assert FILTER == sqrt(0.004)
    assert module.pace(1.0, places.SCALE) == pytest.approx(0.8222, abs=1e-4)
    assert module.FAMILY == (DOUBT, MOVING, LEARNED) and set(module.WAYS) == {
        FROZEN,
        *module.FAMILY,
    }
    made = module.forecast(1.5)
    assert made.__closure__ is not None  # It is made for a season, when one is given.


def test_a_pace_is_chosen_by_the_other_seasons_and_the_one_left_out_has_no_say():
    by = {
        "a": [row("a", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5))],
        "b": [row("b", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5))],
        # The third is nearest at the fastest pace, by far.
        "c": [row("c", scores(3, 9.0, 8.0, 7.0, 6.0, 5.0, 0.1))],
    }
    assert chosen(by, "c") == 1.0  # Its own best is 2.5, and nobody asked it.
    assert chosen(by, "a") == 2.5 and chosen(by, "b") == 2.5
    # Each season counts once, however many ranges it has.
    by["a"] = by["a"] * 50
    # Taken range by range, the fifty of a would outvote the one of c, and b would get 1.
    assert chosen(by, "c") == 1.0 and chosen(by, "b") == 2.5
    # Of two that are as near, the slower.
    level = {s: [row(s, scores(3, 2, 1, 1, 1, 2, 2))] for s in "ab"}
    assert chosen(level, "a") == 0.5
    with pytest.raises(ValueError, match="there is none"):
        chosen({"a": by["a"]}, "a")


def test_each_way_is_judged_with_every_season_counted_once():
    found = (
        [row("a", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), came=7)] * 3  # On its edge: held.
        + [row("a", scores(5, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), came=9)]  # Outside its range.
        + [row("b", scores(1, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), left=5)]
        + [row("c", scores(3, 9.0, 8.0, 7.0, 6.0, 5.0, 0.1))]
    )
    told = judged(found)
    assert told["status"] == "development" and told["steps"] == list(STEPS)
    assert {s: x["chosen"] for s, x in told["seasons"].items()} == {"a": 2.5, "b": 2.5, "c": 1.0}
    a = told["seasons"]["a"]
    assert a[FROZEN] == {"ranges": 4, "score": 3.5, "said": 0.8, "held": 0.75, "width": 4.0}
    assert a[DOUBT]["score"] == 2.0 and a[MOVING]["score"] == 1.0 and a[LEARNED]["score"] == 2.5
    assert told["seasons"]["c"][LEARNED]["score"] == 7.0  # Judged by the pace the others chose.
    every = told["all"]
    assert (
        every[FROZEN]["score"] == pytest.approx((3.5 + 1 + 3) / 3) and every[FROZEN]["ranges"] == 6
    )
    assert every[MOVING]["score"] == pytest.approx((1 + 1 + 7) / 3)
    assert every[MOVING]["nearer"] == 1 and every[DOUBT]["nearer"] == 1  # In season a alone.
    assert every[FROZEN]["held"] == pytest.approx((0.75 + 1 + 1) / 3)
    assert list(told["by_left"]) == ["21–40", "1–10"]
    with pytest.raises(ValueError, match="it takes two seasons"):
        judged([r for r in found if r["season"] == "a"])
    text = module.words(told)
    assert text.splitlines()[2].startswith("**Development.**") and "no forecast is changed" in text
    assert "| a | learned (pace 2.5, chosen by the others) | 2.500 |" in text
    assert "1 of 3 seasons" in text and "pace 2.5" in text
    json.dumps(told)


# From kept moments of an invented league.


def test_the_ranges_of_a_kept_season_are_set_beside_every_pace(two, made, ends):
    steps, found = (0.0, 1.0, 2.5), []
    for s, place in two.items():
        frozen = module.scored(made[s], place, ends[s])
        assert frozen and {r["aim"] for r in frozen} == {"wins"}
        moments = sorted({r["at"] for r in frozen})
        spreads = {at: module.spreads(place, at, steps, draws=300) for at in moments[1:]}
        some = module.ranges(frozen, spreads, steps)
        # The moment that was not played out is left out whole, and no other.
        assert {r["at"] for r in some} == set(moments[1:]) and len(moments) > 2
        found += some
        for r in some:
            assert set(r["said"]) == {FROZEN, *map(name, steps)}
            for x in r["said"].values():
                assert x["low"] <= x["mean"] <= x["high"] and 0 < x["mass"] <= 1 and x["score"] >= 0
        # The frozen forecast's range is the one the kept moment gave, counted as reach counts it.
        r = some[0]
        line = next(x for x in reach.lines(made[s], place, ends[s]) if x["aim"] == "wins"
                    and x["at"] == r["at"] and x["target"]["team"] == r["team"])  # fmt: skip
        assert r["said"][FROZEN]["score"] == line["said"]["score"] and r["came"] == line["came"]
        # What a pace gives is scored by the same rule.
        chances = spreads[r["at"]][name(1.0)][r["team"]]
        assert r["said"][name(1.0)] == module.said(chances, r["came"])
        assert sum(p for _, p in chances) == pytest.approx(1)
        assert module.said(chances, r["came"])["score"] == replays.ranked(chances, r["came"])
    told = judged(found, steps)
    assert set(told["seasons"]) == set(two) and told["all"][FROZEN]["ranges"] == len(found)
    for s in two:
        assert told["seasons"][s]["chosen"] in steps


def test_the_same_moment_and_seed_give_the_same_spread(two):
    place = two["2027"]
    at = min(at for at, _ in yardstick.moments(place))
    one = module.spreads(place, at, (1.0,), draws=200, seed=7)
    assert one == module.spreads(place, at, (1.0,), draws=200, seed=7)
    assert one != module.spreads(place, at, (1.0,), draws=200, seed=8)


def test_the_command_refuses_without_seasons_or_a_folder(capsys):
    assert command.main(["dynamics"]) == 2
    assert "give seasons with --nba" in capsys.readouterr().err
    assert command.main(["dynamics", "--nba", "2026"]) == 2
    assert "--from" in capsys.readouterr().err
