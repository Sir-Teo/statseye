"""What moved and whether it is unusual, the games to come that matter, and results that do most
together: each checked against the seasons themselves, or against playing it out another way."""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import combinations
from math import sqrt
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("numpy")

from test_engine_season_current import _opener, night
from test_engine_season_simulation import UNEVEN, semis, toy
from test_engine_season_simulation import league as small

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import insight as told_by
from statseye.engine.season import places, published, synthetic
from statseye.engine.season.application import Application, _main
from statseye.engine.season.ask import World, against, ask
from statseye.engine.season.change import SeasonComparison, replay
from statseye.engine.season.dashboard import _asked
from statseye.engine.season.history import _between, called, renamed
from statseye.engine.season.insight import (
    came,
    combined,
    coming,
    consequential,
    explained,
    insight,
    moves,
    usual,
)
from statseye.engine.season.providers import Matchup, Matrix, Strengths
from statseye.engine.season.server import respond

__all__ = ["night"]  # Used by name, as a fixture.

A, B, C, D = synthetic.four().competition.ids  # alder-bay, brinmouth, corran, dunmere
NOON = "T12:00:00Z"
WAS, NOW = "2026-11-08" + NOON, "2026-11-10" + NOON
"""Between them the two games of the evening of 9 November."""
DRAWS = 600


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return places.league(tmp_path_factory.mktemp("insight") / "four.sqlite")


@pytest.fixture(scope="module")
def app(place):
    return Application([place], patience=None)


@pytest.fixture(scope="module")
def s(app):
    return app.select({"cutoff": NOW, "draws": DRAWS})


@pytest.fixture(scope="module")
def two(app, s):
    """The season on two days, each with the chances learned from it."""
    was = app.world(app.select({"cutoff": WAS, "draws": DRAWS})).before
    return was, app.world(s).before


@pytest.fixture(scope="module")
def every():
    """A small season, every way it can go."""
    return small(rules=toy(bracket=semis())).simulate(
        provider=Matrix(UNEVEN, neutral="average"), exact=True
    )


def asks(future):
    return {(t, w): _asked(future, t)[w] for t in future.competition.ids for w in _main(future)}


def fixed(season):
    """Chances that no result changes."""
    return Strengths({A: 4.0, B: 2.0, C: 0.0, D: -3.0}, home=2.5, sd=12.0)


def pair(days=(11, 14), draws=DRAWS, learn=fixed):
    return [synthetic.four(d).simulate(draws, seed=3, provider=learn(None)) for d in days]


# What came in between.


def test_what_came_in_between_has_the_chance_it_had(two):
    was, now = two
    found = came(was, now)
    over = [f for f in now.season.settled if was.season.fixture(f.id).status != "settled"]
    assert [r["game"] for r in found] == [f.id for f in over] and len(over) == 2
    for r, f in zip(found, over, strict=True):
        winner = f.home if f.result.winner > 0 else f.away
        assert r["kind"] == "result" and r["why"] is None
        # It is the chance the game was played with in those seasons, as Ask has it of one game,
        # and what they count out is near it.
        (row,) = ask(World(future=was), f"chance of beats({winner}, {f.id})").rows
        assert row["how"] == "direct" and r["chance"] == pytest.approx(row["value"], abs=1e-12)
        assert r["chance"] == pytest.approx(
            was.probability(was.wins_fixture(f.id, winner)), abs=6 * row["sampled"]["error"])  # fmt: skip
        assert r["result"] == {"winner": f.result.winner, "home": f.result.home,
                               "away": f.result.away}  # fmt: skip


def test_a_game_under_way_has_no_chance_told_and_a_correction_cannot_be_put_to_them(two):
    was, now = two
    (one, other) = [r["game"] for r in came(was, now)]

    def put(future, **how):
        season = future.season
        return replace(season, fixtures=tuple(
            replace(f, **how) if f.id == one else f for f in season.fixtures))  # fmt: skip

    on = put(now, status="in_progress", result=None).simulate(
        50, seed=1, provider=now.provider,
        live={one: now.provider.law(Matchup(*now.season.fixture(one).sides, "regular"))},
    )  # fmt: skip
    found = {r["game"]: r for r in came(was, on)}
    assert (found[one]["kind"], found[one]["chance"], found[one]["why"]) == (
        "under way", None, None)  # fmt: skip
    assert found[other]["kind"] == "result"
    # Told another way later, the same game is a correction, which no season before it has.
    f = now.season.fixture(one)
    told = replace(f.result, home=f.result.away, away=f.result.home, winner=-f.result.winner)
    (r,) = came(now, replay(now, put(now, result=told)))
    assert r["kind"] == "corrected" and r["chance"] is None
    assert "corrected, which no season simulated before it has" in r["why"]


# How far such games usually move a chance.


def test_the_usual_move_is_that_of_playing_the_games_over(two, place, monkeypatch):
    """Worked out here from the earlier seasons one at a time, with the chances learned again."""
    was, now = two
    monkeypatch.setattr(told_by, "WAYS", 7)
    monkeypatch.delattr(places._Shared, "near")  # The chances themselves, and not nearly.
    results, wanted = came(was, now), asks(now)
    told, why = usual(was, now, place.chances, wanted, results)
    assert why is None
    games, found = [r["game"] for r in results], {k: [] for k in wanted}
    for n in range(7):
        draw = int(DRAWS * (n + 0.5) / 7)
        went = {f.id: f for f in was.path(draw).season.fixtures}
        season = replace(was.season, cutoff=now.season.cutoff, fixtures=tuple(
            went[f.id] if f.id in games else f for f in was.season.fixtures))  # fmt: skip
        assert len(season.settled) == len(was.season.settled) + 2
        again = replay(was, season, provider=place.chances(season))
        for k, e in wanted.items():
            found[k].append(again.probability(e) - was.probability(e))
    for k, v in found.items():
        assert told[k][0] == pytest.approx(sqrt(np.mean(np.square(v))), abs=1e-12)
        assert told[k][1] == pytest.approx(max(map(abs, v)), abs=1e-12)
    assert max(size for size, _ in told.values()) > 0.02


def test_a_game_still_on_is_played_to_its_end(two, place):
    """It counts as much as its result would: too much is said to be usual there, and not too
    little."""
    was, now = two
    over = came(was, now)
    on = [over[0] | {"kind": "under way", "chance": None}, over[1]]
    wanted = asks(now)
    assert usual(was, now, place.chances, wanted, on) == usual(
        was, now, place.chances, wanted, over)  # fmt: skip


def test_both_sides_of_a_replay_are_made_nearly(two, place, monkeypatch):
    """However coarse it is, a season played as it was has not moved."""
    was, now = two
    monkeypatch.setattr(places, "NEAR", 0.04)
    results, wanted = came(was, now), asks(now)
    far = places._Shared.rated({A: 4.0, B: 2.0, C: 0.0, D: -3.0}, home=2.5)
    same = replay(was, was.season, provider=far)
    nearly = replay(was, was.season, provider=far.near())
    assert any(abs(nearly.probability(e) - same.probability(e)) > 0.01 for e in wanted.values())
    monkeypatch.setattr(told_by, "WAYS", 3)
    told, _ = usual(same, now, lambda season: far, wanted, results)
    games, found = {r["game"] for r in results}, {k: [] for k in wanted}
    for draw in (100, 300, 500):
        went = {f.id: f for f in same.path(draw).season.fixtures}
        season = replace(same.season, cutoff=now.season.cutoff, fixtures=tuple(
            went[f.id] if f.id in games else f for f in same.season.fixtures))  # fmt: skip
        again = replay(same, season, provider=far.near())
        for k, e in wanted.items():
            found[k].append(abs(again.probability(e) - nearly.probability(e)))
    assert {k: most for k, (_, most) in told.items()} == pytest.approx(
        {k: max(v) for k, v in found.items()}, abs=1e-12)  # fmt: skip


def test_games_after_the_table_are_played_over_with_a_score(app, place):
    """In the last rounds only winners are drawn, and the chances are learned from margins."""
    was, now = (app.world(app.select({"cutoff": t, "draws": DRAWS})).before
                for t in ("2026-11-17T22:00:00Z", "2026-11-18T12:00:00Z"))  # fmt: skip
    results = came(was, now)
    assert results and all(r["kind"] == "result" and r["game"] in was._knocked for r in results)
    for r in results:
        f = now.season.fixture(r["game"])
        winner = f.home if f.result.winner > 0 else f.away
        assert r["chance"] == pytest.approx(was.probability(was.wins_fixture(f.id, winner)))
        assert 0.05 < r["chance"] < 0.95
    told, why = usual(was, now, place.chances, asks(now), results)
    assert why is None and max(size for size, _ in told.values()) > 0.01
    # The scores are the game's own: by as much, as often, as its law says for that winner.
    f = was.season.fixture(results[0]["game"])
    law = was.provider.law(told_by._matchup(was.season, f))
    for side in (1, -1):
        drawn = [told_by._scored(was, f, side, n) for n in range(400)]
        gaps = np.array([x.home - x.away for x in drawn])
        assert all(x.winner == side for x in drawn) and (np.sign(gaps) == side).all()
        here = law.winner == side
        mean = law.chance[here] @ law.margin[here] / law.chance[here].sum()
        spread = sqrt(law.chance[here] @ (law.margin[here] - mean) ** 2 / law.chance[here].sum())
        assert gaps.mean() == pytest.approx(mean, abs=4 * spread / 20)
        assert told_by._scored(was, f, side, 7) == drawn[7]


def test_a_game_of_a_later_round_listed_since_was_played_all_along(app, place):
    """Its second game is listed only once the first is over, and every season has it."""
    was, now = (app.world(app.select({"cutoff": t, "draws": DRAWS})).before
                for t in ("2026-11-14T12:00:00Z", "2026-11-18T12:00:00Z"))  # fmt: skip
    new = [f for f in now.season.fixtures if f.id not in {x.id for x in was.season.fixtures}]
    assert new and all(f.stage != "regular" for f in new)
    if any(r["why"] is None for r in came(was, now) if r["game"] in {f.id for f in new}):
        raise AssertionError("they were listed")
    results, rows, why = moves(was, now, asks(now), place.chances)
    assert why is None and all(r["why"] is None for r in results)
    for r in results:
        if r["game"] in {f.id for f in new} and r["kind"] == "result":
            assert 0 < r["chance"] < 1
    before = told_by._listing(was, now)
    assert before is not was
    for e in asks(now).values():
        assert before.probability(e) == was.probability(e)
    assert all(r["was"] == was.probability(asks(now)[r["team"], r["what"]]) for r in rows)
    assert told_by._listing(now, now) is now


def test_every_way_is_one_of_the_seasons_taken_evenly(every):
    """Where every way is listed, a likely way is taken as often as it is likely."""
    f = every.season.remaining[0]
    now = replay(every, every.season.scenario(force={f.id: f.home}))
    result = [{"game": f.id, "kind": "result", "why": None}]
    e = every.team(f.home).champion
    told, _ = usual(every, now, lambda season: every.provider, {0: e}, result)
    size, most = told[0]
    home = every.probability(every.wins_fixture(f.id, f.home))
    gains = [now.probability(e) - every.probability(e),
             replay(every, every.season.scenario(force={f.id: f.away})).probability(e)
             - every.probability(e)]  # fmt: skip
    near = round(home * told_by.WAYS) / told_by.WAYS
    assert size == pytest.approx(sqrt(near * gains[0] ** 2 + (1 - near) * gains[1] ** 2), abs=1e-12)
    assert most == pytest.approx(max(map(abs, gains)), abs=1e-12)


def test_no_usual_move_is_told_where_there_is_none_to_tell(two):
    was, now = two
    results, wanted = came(was, now), asks(now)
    # Chances that came from elsewhere than the results.
    told, why = usual(was, now, fixed, wanted, results)
    assert told is None and "not learned from the season's results alone" in why
    lost = [results[0] | {"why": "the earlier seasons do not play it"}, results[1]]
    told, why = usual(was, now, fixed, wanted, lost)
    assert told is None and why == (
        "1 of the games in between is not to be played over: the earlier seasons do not play it"
    )
    # No game in between: nothing was to move, whatever made the chances.
    told, why = usual(was, now, fixed, wanted, [])
    assert why is None and set(told.values()) == {(0.0, 0.0)}


def test_chances_made_nearly_are_near_and_are_never_taken_for_the_others(place, two):
    own = two[0].provider
    near = own.near()
    assert near.id != own.id
    for home, away in ((A, B), (C, D), (D, A)):
        for neutral in (False, True):
            m = Matchup(home, away, "regular", neutral)
            one, two_ = own.law(m), near.law(m)
            mean = [float(x.chance @ x.margin) for x in (one, two_)]
            assert mean[0] == pytest.approx(mean[1], abs=0.1)
    # Two teams as far apart have one law, whoever they are.
    alike = places._Shared.rated({A: 3.0, B: 1.0, C: 2.0, D: 0.0}, home=2.0).near()
    assert alike.law(Matchup(A, B, "regular")) is alike.law(Matchup(C, D, "regular"))
    assert alike.law(Matchup(A, B, "regular")) is not alike.law(Matchup(B, A, "regular"))


# The rule.


def test_a_move_is_told_with_its_error_its_causes_and_what_is_usual(two, place):
    was, now = two
    results, rows, why = moves(was, now, asks(now), place.chances)
    assert why is None and len(results) == 2 and len(rows) == len(asks(now))
    assert [abs(r["by"]) for r in rows] == sorted((abs(r["by"]) for r in rows), reverse=True)
    for r in rows:
        x = SeasonComparison(was, now).probability(_asked(now, r["team"])[r["what"]])
        assert (r["was"], r["now"], r["by"], r["error"]) == x[:4]
        assert r["clear"] == (abs(x.delta) > 3 * x.standard_error + 1e-12)
        assert {p["kind"] for p in r["parts"]} == {"results", "provider"}
        assert sum(p["by"] for p in r["parts"]) + r["left"] == pytest.approx(r["by"], abs=1e-12)
        assert r["left"] == pytest.approx(0, abs=1e-12)
        sizes = [abs(p["by"]) for p in r["parts"]]
        assert sizes == sorted(sizes, reverse=True)
        bar = max(r["usual"], r["error"])
        assert r["times"] == (pytest.approx(abs(r["by"]) / bar) if bar else None)
        assert r["unusual"] == (abs(r["by"]) >= told_by.LEAST and abs(r["by"]) > 3 * bar
                                and abs(r["by"]) > r["most"])  # fmt: skip


def test_ordinary_results_are_seldom_unusual_and_other_news_is(two, place, monkeypatch):
    """Nights that went as some of the earlier seasons had them, judged by the others."""
    was, now = two
    wanted, results = asks(now), came(was, now)
    games = [r["game"] for r in results]
    told, _ = usual(was, now, place.chances, wanted, results)
    flagged = asked = 0
    for draw in range(0, DRAWS, 25):
        went = {f.id: f for f in was.path(draw).season.fixtures}
        season = replace(was.season, cutoff=now.season.cutoff, fixtures=tuple(
            went[f.id] if f.id in games else f for f in was.season.fixtures))  # fmt: skip
        again = replay(was, season, provider=place.chances(season))
        for k, e in wanted.items():
            x = SeasonComparison(was, again).probability(e)
            size, most = told[k]
            asked += x.delta != 0
            flagged += abs(x.delta) >= told_by.LEAST and abs(x.delta) > max(
                3 * max(size, x.standard_error), most)  # fmt: skip
    assert asked > 60 and flagged <= asked / 50
    # The same games, and one side much better than any result made it.
    better = places._Shared.rated({A: 25.0, B: 0.0, C: 0.0, D: 0.0}, home=2.0)
    changed = replay(now, now.season, provider=better)
    _, rows, why = moves(was, changed, wanted, place.chances)
    odd = [r for r in rows if r["unusual"]]
    assert why is None and (A, "champion") in {(r["team"], r["what"]) for r in odd}
    assert {r["because"] for r in odd} == {told_by.KINDS["provider"]}
    assert all(r["because"] is None for r in rows if not r["unusual"])


def test_a_move_no_further_than_one_of_those_ways_is_not_unusual(two, monkeypatch):
    """One way in forty may move it far, and the root of the mean square is then still small."""
    was, now = two
    wanted = asks(now)
    by = max(abs(r["by"]) for r in moves(was, now, wanted, fixed)[1])
    for far, odd in ((by * 0.99, True), (by * 1.01, False)):
        monkeypatch.setattr(told_by, "usual", lambda *a, far=far: (
            dict.fromkeys(wanted, (1e-4, far)), None))  # fmt: skip
        monkeypatch.setattr(told_by, "FAR", 1.0)
        assert moves(was, now, wanted, fixed)[1][0]["unusual"] is odd


def test_with_no_game_in_between_whatever_moved_it_is_unusual():
    was, _ = pair()
    better = Strengths({A: 4.0, B: 2.0, C: 0.0, D: 9.0}, home=2.5, sd=12.0)
    now = replay(was, was.season, provider=better)
    results, rows, why = moves(was, now, asks(now), fixed)
    assert results == [] and why is None
    first = next(r for r in rows if (r["team"], r["what"]) == (D, "champion"))
    assert first["unusual"] and first["usual"] == first["most"] == 0
    assert first["times"] == pytest.approx(first["by"] / first["error"])
    # And a season set against itself has not moved.
    _, rows, _ = moves(was, was, asks(was), fixed)
    assert not any(r["by"] or r["unusual"] or r["parts"] for r in rows)
    assert all(r["times"] is None for r in rows)


def test_a_small_move_is_never_unusual(monkeypatch):
    was, _ = pair(draws=2000)
    better = Strengths({A: 4.0, B: 2.0, C: 0.0, D: -2.6}, home=2.5, sd=12.0)
    now = replay(was, was.season, provider=better)
    _, rows, _ = moves(was, now, asks(now), fixed)
    moved = max(abs(r["by"]) for r in rows)
    assert 0 < moved
    monkeypatch.setattr(told_by, "LEAST", moved * 1.01)
    assert not any(r["unusual"] for r in moves(was, now, asks(now), fixed)[1])


# Why.


def test_why_adds_up_by_kind_and_by_game(two):
    was, now = two
    event = now.team(A).champion
    results = came(was, now)
    told = explained(was, now, event, results)
    assert told["from"] == was.probability(event) and told["to"] == now.probability(event)
    assert told["renamed"] == 0 and told["untold"] is None
    for name in ("kinds", "parts"):
        assert sum(p["by"] for p in told[name]) == pytest.approx(told["by"], abs=1e-12)
        for p in told[name]:
            assert p["by"] == pytest.approx(sum(p["orders"]) / 2, abs=1e-12)
    assert told["left"] == pytest.approx(0, abs=1e-12)
    games = {p["game"]: p for p in told["parts"]}
    assert set(games) == {r["game"] for r in results} | {None}
    for r in results:
        assert {k: games[r["game"]][k] for k in ("home", "away", "result", "chance", "kind")} == {
            k: r[k] for k in ("home", "away", "result", "chance", "kind")}  # fmt: skip
    assert games[None]["kind"] == "provider"
    assert games[None]["words"] == "the teams' chances, worked out again"


def rename(season, id, name):
    """The season once a game is listed by another source, which gives it a name of its own."""
    return replace(season, fixtures=tuple(
        replace(f, id=name, listed=(("invented", id), ("other", name))) if f.id == id else f
        for f in season.fixtures))  # fmt: skip


def test_a_game_that_changed_its_name_is_the_same_game(two, place):
    """From its day on a game goes by the name its follower gives it."""
    was, now = two
    one, other = [r["game"] for r in came(was, now)]
    later = replay(now, rename(now.season, one, "401"))
    assert renamed(was.season, later.season) == {"401": one}
    assert renamed(was.season, now.season) == {} == renamed(later.season, later.season)
    assert called(now.season, {}) is now.season
    # Listed under both names, at either time, they are told apart.
    f = later.season.fixture("401")
    both = replace(later.season, fixtures=(*later.season.fixtures, now.season.fixture(one)))
    assert renamed(was.season, both) == {}
    known = replace(was.season, fixtures=(*was.season.fixtures, replace(f, listed=())))
    assert renamed(known, later.season) == {}
    plain, rows, why = moves(was, now, asks(now), place.chances)
    results, again, why_ = moves(was, later, asks(now), place.chances)
    assert why is why_ is None
    assert [r["game"] for r in results] == ["401", other]
    assert [r | {"game": one if r["game"] == "401" else r["game"]} for r in results] == plain
    assert again == rows
    event = now.team(A).champion
    told = explained(was, later, event, results)
    same = explained(was, now, event, plain)
    assert told["renamed"] == 1 and told["untold"] is None
    assert {p["game"] for p in told["parts"]} == {"401", other, None}
    assert [p["by"] for p in told["parts"]] == [p["by"] for p in same["parts"]]
    assert next(p for p in told["parts"] if p["game"] == "401")["chance"] == results[0]["chance"]


def test_a_renamed_game_still_to_come_leaves_what_its_other_random_numbers_do(two):
    """What was published is told as it was, and the part that is of no news is said to be."""
    was, now = two
    f = now.season.remaining[0]
    later = replay(now, rename(now.season, f.id, "402"))
    event = now.team(A).champion
    told = explained(was, later, event, came(was, now))
    assert told["by"] == pytest.approx(
        later.probability(event) - was.probability(event), abs=1e-12)  # fmt: skip
    assert later.probability(event) != now.probability(event)
    assert told["left"] == pytest.approx(
        later.probability(event) - now.probability(event), abs=1e-12)  # fmt: skip
    for name in ("kinds", "parts"):
        assert sum(p["by"] for p in told[name]) + told["left"] == pytest.approx(
            told["by"], abs=1e-12)  # fmt: skip


def test_half_the_news_can_make_no_season_and_that_is_said(two):
    """A game taken off and another put on, where one without the other is too many games."""
    was, now = two
    f = now.season.remaining[0]
    swapped = replay(now, replace(now.season, fixtures=tuple(
        replace(x, id="another", listed=()) if x.id == f.id else x
        for x in now.season.fixtures)))  # fmt: skip
    told = explained(was, swapped, now.team(A).champion, came(was, now))
    assert told["parts"] is None and "owed and not listed" in told["untold"]
    assert told["kinds"] and sum(p["by"] for p in told["kinds"]) + told["left"] == pytest.approx(
        told["by"], abs=1e-12)  # fmt: skip


def test_the_editions_follow_a_renamed_game_too(app, monkeypatch):
    """What a result did in the seasons of the edition before it, whatever it is called since."""
    from statseye.engine.season import horizons
    from statseye.engine.season.edition import edition

    one, later = (edition(app, cutoff=t, draws=DRAWS) for t in (WAS, NOW))
    h = SimpleNamespace(app=app)
    plain = _between(h, A, "champion", one, later)
    assert len(plain["results"]) == 2 and all(
        r["alone"]["chance"] is not None for r in plain["results"])  # fmt: skip
    game, was = plain["results"][0]["game"], horizons.future

    def future(app, s):
        found = was(app, s)
        if s.cutoff != instant(NOW):
            return found
        return SimpleNamespace(future=found.future, season=rename(found.season, game, "401"))

    monkeypatch.setattr(horizons, "future", future)
    again = _between(h, A, "champion", one, later)
    assert again["results"][0]["game"] == "401"
    assert [r["alone"] for r in again["results"]] == [r["alone"] for r in plain["results"]]


# The games to come that matter most.


def test_the_games_to_come_are_those_that_start_in_those_days(two):
    _, now = two
    left = now.season.remaining
    for days in (1, 3, 30):
        until = now.season.cutoff + timedelta(days=days)
        assert [f.id for f in coming(now, days)] == [f.id for f in sorted(
            left, key=lambda f: (f.starts, f.id)) if f.starts <= until]  # fmt: skip
    assert len(coming(now, 1)) < len(coming(now, 30))
    for bad in (0, 367, 2.0, True):
        with pytest.raises(ValueError, match="whole number, from 1 to 366"):
            coming(now, bad)


def decided(future):
    """The share of each season whose champion no tie leaves open, of all such seasons."""
    share = np.where(future._held["open"], 0.0, future._share)
    return share / share.sum()


def title(future):
    return lambda t: future.team(t).champion


def test_a_game_matters_by_how_much_of_the_title_changes_hands(every):
    """Every way listed: half of all that teams gain and lose, weighted by how it may go."""
    games, share = sorted(every.season.remaining, key=lambda f: f.id), decided(every)
    rows = {r["game"]: r for r in consequential(every, title(every), games, 100)}
    assert len(rows) == len(games)
    for f in games:
        wanted, teams = 0.0, {t: 0.0 for t in every.competition.ids}
        for winner in (f.home, f.away):
            way = every.wins_fixture(f.id, winner).holds(every.columns)
            p = share[way].sum()
            for t in teams:
                won = every.team(t).champion.holds(every.columns)
                by = abs(share[way & won].sum() / p - share[won].sum())
                teams[t] += p * by
                wanted += p * by / 2
        r = rows[f.id]
        assert r["moves"] == pytest.approx(wanted, abs=1e-12) and r["error"] == 0
        assert r["clear"] == (wanted > 1e-12)
        assert [w["winner"] for w in r["ways"]] == [f.home, f.away]
        first = sorted(teams.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        assert r["teams"][0]["by"] == pytest.approx(first[1], abs=1e-12)
        for t in r["teams"]:
            assert t["by"] == pytest.approx(teams[t["team"]], abs=1e-12)
            back = sum(w["chance"] * x for w, x in zip(r["ways"], t["then"], strict=True))
            assert back == pytest.approx(t["now"], abs=1e-12)
    sizes = [r["moves"] for r in consequential(every, title(every), games, 3)]
    assert (
        len(sizes) == 3 and sizes == sorted((r["moves"] for r in rows.values()), reverse=True)[:3]
    )


def test_a_game_that_says_nothing_does_not_lead_by_luck(two):
    """Asked of what no game bears on, the games come out about nothing, either side of it."""
    _, now = two
    luck = np.random.default_rng(4)
    from statseye.engine.query import Event

    found = []
    for _ in range(40):
        drawn = luck.integers(0, 4, now.rows)
        events = {t: Event(t, set(), lambda c, k=k, d=drawn: d == k, family="luck")
                  for k, t in enumerate(now.competition.ids)}  # fmt: skip
        found += consequential(now, events.__getitem__, coming(now, 30), 100)
    sizes = np.array([r["moves"] / r["error"] for r in found])
    assert abs(sizes.mean()) < 4 / sqrt(len(sizes)) + 0.1
    assert 0.8 < sizes.std() < 1.2
    assert sum(r["clear"] for r in found) <= len(found) / 50


def test_what_a_game_moves_is_told_from_seasons_that_did_not_find_it(two):
    """By hand: which teams each result raises from the even seasons, and how far from the odd."""
    _, now = two
    games = coming(now, 30)
    rows = {r["game"]: r for r in consequential(now, title(now), games, 100)}
    open_ = now._held["open"]
    first, second = np.flatnonzero(~open_)[::2], np.flatnonzero(~open_)[1::2]
    won = np.array(
        [now._held["winner"][:, -1] == now.plan.at[t] for t in now.competition.ids], float
    )
    for f in games:
        home = now.wins_fixture(f.id, f.home).holds(now.columns)
        total = 0.0
        for way in (home, ~home):
            for y in won:
                cov = [np.mean(way[k] * (y[k] - y[k].mean())) for k in (first, second)]
                total += np.sign(cov[0]) * cov[1] / 2
        assert rows[f.id]["moves"] == pytest.approx(total, abs=1e-12)


# Results that go together.


def brute(future, event, games, size):
    """Every combination of results of so many games: its chance, and the event's given it."""
    share, hit = decided(future), event.holds(future.columns)
    found = {}
    for picked in combinations(games, size):
        for sides in np.ndindex(*[2] * size):
            both = np.ones(future.rows, bool)
            names = []
            for f, k in zip(picked, sides, strict=True):
                both &= future.wins_fixture(f.id, f.sides[k]).holds(future.columns)
                names.append((f.id, f.sides[k]))
            p = share[both].sum()
            if p:
                found[frozenset(names)] = (p, share[both & hit].sum() / p)
    return found


@pytest.mark.parametrize("size", [2, 3])
def test_the_combinations_found_are_the_ones_there_are(every, size):
    event = every.team(every.competition.ids[0]).champion
    games = sorted(every.season.remaining, key=lambda f: f.id)
    told = combined(every, event, games, size, top=2)
    base = every.probability(event)
    assert told["base"] == pytest.approx(base, abs=1e-12)
    known = brute(every, event, games, size)
    ones = brute(every, event, games, 1)
    best = {"raise": max(t for _, t in known.values()), "lower": min(t for _, t in known.values())}
    for name in ("raise", "lower"):
        assert told[name][0]["then"] == pytest.approx(best[name], abs=1e-12)
        used = [r["game"] for x in told[name] for r in x["results"]]
        assert len(used) == len(set(used))  # No game twice in a list.
    for x in [x for name in ("raise", "lower", "beyond") for x in told.get(name, [])]:
        key = frozenset((r["game"], r["winner"]) for r in x["results"])
        assert (x["chance"], x["then"]) == pytest.approx(known[key], abs=1e-12)
        alone = [ones[frozenset([k])][1] for k in key]
        assert sorted(r["then"] for r in x["results"]) == pytest.approx(sorted(alone), abs=1e-12)
        assert x["added"] == pytest.approx(base + sum(a - base for a in alone), abs=1e-12)
        assert len({r["game"] for r in x["results"]}) == size
        assert x["beyond"] == pytest.approx(x["then"] - x["added"], abs=1e-12)
        assert x["by"] == pytest.approx(x["then"] - base, abs=1e-12)
        assert x["error"] == x["beyond_error"] == 0 and x["seasons"] is None and x["clear"]
    if size == 3:
        assert "beyond" not in told
        return
    most = max(abs(t - sum(ones[frozenset([k])][1] for k in key) + base)
               for key, (_, t) in known.items())  # fmt: skip
    assert abs(told["beyond"][0]["beyond"]) == pytest.approx(most, abs=1e-12)


def test_a_combination_is_told_from_the_seasons_that_did_not_find_it(two):
    _, now = two
    event = now.team(A).wins >= 8
    told = combined(now, event, coming(now, 30), 2, top=3)
    assert told["raise"] and told["lower"]
    kept = np.arange(now.rows)[1::2]
    hit = event.holds(now.columns)[kept]
    assert told["base"] == pytest.approx(hit.mean(), abs=1e-12)
    for x in told["raise"] + told["lower"]:
        both = np.ones(len(kept), bool)
        for r in x["results"]:
            both &= now.wins_fixture(r["game"], r["winner"]).holds(now.columns)[kept]
        assert x["seasons"] == both.sum() and x["then"] == pytest.approx(
            hit[both].mean(), abs=1e-12
        )
        assert x["chance"] == pytest.approx(both.mean(), abs=1e-12)
        # The error, by drawing those seasons over.
        luck = np.random.default_rng(1).integers(0, len(kept), (4000, len(kept)))
        b, h = both[luck], hit[luck]
        again = (b & h).sum(1) / b.sum(1) - h.mean(1)
        assert x["error"] == pytest.approx(again.std(), rel=0.1)
        assert x["clear"] == (abs(x["by"]) > 3 * x["error"] + 1e-12)


def test_three_results_are_of_three_games():
    f = synthetic.four(8).simulate(6000, seed=2, provider=fixed(None))
    event = f.team(A).wins >= 5
    told = combined(f, event, coming(f, 60), 3, top=3)
    rows = told["raise"] + told["lower"]
    assert told["raise"] and told["lower"]
    assert all(len({r["game"] for r in x["results"]}) == 3 for x in rows)
    best = combined(f, event, coming(f, 60), 2, top=1)["raise"][0]
    assert told["raise"][0]["by"] > best["by"] > 0


def test_what_two_do_beyond_each_alone_has_its_own_error(two):
    _, now = two
    event = now.team(A).champion
    x = combined(now, now.team(A).wins >= 8, coming(now, 30), 2, top=1)["raise"][0]
    kept = np.arange(now.rows)[1::2]
    ways = [now.wins_fixture(r["game"], r["winner"]).holds(now.columns)[kept] for r in x["results"]]
    hit = (now.team(A).wins >= 8).holds(now.columns)[kept]
    luck = np.random.default_rng(2).integers(0, len(kept), (4000, len(kept)))
    a, b, h = ways[0][luck], ways[1][luck], hit[luck]
    given = lambda k: (k & h).sum(1) / k.sum(1)  # noqa: E731
    again = given(a & b) - given(a) - given(b) + h.mean(1)
    assert x["beyond_error"] == pytest.approx(again.std(), rel=0.1)
    assert event is not None


def test_a_combination_few_seasons_have_is_not_listed(two):
    """However sure the chance looks in them."""
    _, now = two
    games = coming(now, 30)
    found = 0
    for f, g in combinations(games, 2):
        for one, other in [(a, b) for a in f.sides for b in g.sides]:
            event = now.wins_fixture(f.id, one) & now.wins_fixture(g.id, other)
            support = event.holds(now.columns)[~now._held["open"]][::2].sum()
            listed = [{r["game"] for r in x["results"]}
                      for x in combined(now, event, games, 2, top=1)["raise"]]  # fmt: skip
            assert ({f.id, g.id} in listed) == (support >= 100)
            found += support >= 100
    assert found


def test_nothing_is_found_where_there_is_nothing(two):
    """Asked of luck alone, hardly anything stands out, and what does is not told as clear."""
    from statseye.engine.query import Event

    _, now = two
    luck = np.random.default_rng(5)
    listed = clear = 0
    for _ in range(30):
        drawn = luck.random(now.rows) < 0.3
        told = combined(now, Event("luck", set(), lambda c, d=drawn: d, family="luck"),
                        coming(now, 30), 2)  # fmt: skip
        rows = [x for k in ("raise", "lower", "beyond") for x in told[k]]
        listed += len(rows)
        clear += sum(x["clear"] for x in rows)
    assert listed < 15 and clear == 0


def test_combinations_that_cannot_be_asked_for_are_refused(two):
    _, now = two
    event = now.team(A).champion
    with pytest.raises(ValueError, match="2 results or 3"):
        combined(now, event, coming(now, 30), 4)
    with pytest.raises(Unsupported, match="fewer than 3 games"):
        combined(now, event, coming(now, 30)[:2], 3)
    with pytest.raises(Unsupported, match="no game"):
        consequential(now, title(now), [])


# One question, then and now.


def test_one_question_is_asked_of_both(two):
    was, now = two
    worlds = World(future=was), World(future=now)
    told = against(*worlds, f"chance of champion({A}) given wins({A}) >= 6")
    (r,) = told["rows"]
    given = [f.given(f.team(A).wins >= 6) for f in (was, now)]
    assert [r["was"], r["now"]] == pytest.approx(
        [f.probability(f.team(A).champion) for f in given], abs=1e-12)  # fmt: skip
    x = SeasonComparison(*given).probability(given[1].team(A).champion)
    assert (r["by"], r["error"]) == (x.delta, x.standard_error) and r["why"] is None
    told = against(*worlds, "average of wins(team) for each team")
    for r in told["rows"]:
        x = SeasonComparison(was, now).mean(now.team(r["team"]).wins)
        assert (r["was"], r["now"], r["by"], r["error"]) == x[:4]


def test_a_question_that_means_other_games_has_no_move(two):
    was, now = two
    (r,) = against(World(future=was), World(future=now), f"average of wins({A}, next(2))")["rows"]
    assert r["by"] is None and "other games at each time" in r["why"]
    assert r["was"] is not None and r["now"] is not None
    # The same games under other names are the same games.
    first = now.season.remaining[0]
    later = replay(now, rename(now.season, first.id, "402"))
    ask = f"average of wins({first.home}, next(2))"
    worlds = World(future=now), World(future=later)
    assert against(*worlds, ask)["rows"][0]["by"] is None
    told = against(*worlds, ask, renamed(now.season, later.season))["rows"][0]
    ids = [f.id for f in now.season.remaining if first.home in f.sides][:2]
    sums = [sum(f.wins_fixture(names.get(id, id), first.home).holds(f.columns).astype(float)
                for id in ids) for f, names in ((now, {}), (later, {first.id: "402"}))]  # fmt: skip
    assert told["why"] is None and told["by"] == pytest.approx(
        np.mean(sums[1] - sums[0]), abs=1e-12
    )
    assert told["error"] == pytest.approx(np.std(sums[1] - sums[0]) / sqrt(DRAWS), rel=0.01)


def test_what_cannot_be_asked_of_two_times_is_refused(two):
    worlds = World(future=two[0]), World(future=two[1])
    game = two[1].season.remaining[0]
    for question in (f"stakes of champion({A})", f"path to champion({A}) at 60%",
                     f"chance of champion({A}) if {game.id} = {game.home}"):  # fmt: skip
        with pytest.raises(Unsupported):
            against(*worlds, question)
    over = came(*two)[0]
    with pytest.raises(Unsupported, match="now: "):
        against(*worlds, f"chance of beats({over['home']}, {over['game']}) "
                f"given wins({A}) > 40")  # fmt: skip


# As the application serves it.


def test_the_view_tells_the_same_as_the_parts(app, s, two, place):
    was, now = two
    d = insight(app, s, back=2)
    assert d["now"]["simulation"] == now.id and d["was"]["simulation"] == was.id
    assert d["now"]["published"] is None and d["rule"] == {"times": 3.0, "least": 0.01, "ways": 40}
    results, rows, why = moves(was, now, asks(now), place.chances)
    assert (d["results"], d["moves"], d["why"]) == (results, rows, why)
    assert d["unusual"] == [r for r in rows if r["unusual"]]
    assert insight(app, s, back=2, top=2)["moves"] == rows[:2]
    assert insight(app, s, since=WAS)["moves"] == rows
    assert insight(app, s)["was"]["cutoff"] == "2026-11-09T12:00:00.000000Z"
    w = insight(app, s, "why", back=2, team=C)
    assert w["move"] == next(r for r in rows if (r["team"], r["what"]) == (C, "champion"))
    assert w["was"]["simulation"] == was.id and w["by"] == w["move"]["by"]
    g = insight(app, s, "games", days=30, top=2)
    assert g["games"] == consequential(now, title(now), coming(now, 30), 2)
    assert g["was"] is None and g["count"] == len(coming(now, 30))
    t = insight(app, s, "together", days=30, team=C, size=3)
    event = now.team(C).champion
    plain = combined(now, event, coming(now, 30), 3, 3)
    assert [{k: v for k, v in x.items() if k != "asked"} for x in t["raise"]] == plain["raise"]
    assert t["now_at"] == now.probability(event)
    a = insight(app, s, "asked", back=2, question=f"chance of champion({C})")
    assert a["rows"][0]["by"] == w["by"]


def test_a_combination_can_be_asked_for_in_words(app, s, two):
    """It is written out, and Ask gives its chance, from every season and not from half."""
    from statseye.engine.season.ask import ask

    _, now = two
    results = [{"winner": f.home, "game": f.id} for f in coming(now, 30)[:2]]
    text = told_by._question(now, A, "Alder Bay", "champion", results)
    assert told_by._question(now, A, "Alder Bay", "reaches final", results) is None
    drawn = [*results, {"winner": None, "game": "game-12-1"}]
    assert told_by._question(now, A, "Alder Bay", "champion", drawn) is None
    (r,) = ask(World(future=now), text).rows
    ways = [now.wins_fixture(x["game"], x["winner"]) for x in results]
    given = now.given(ways[0] & ways[1])
    assert r["value"] == pytest.approx(given.probability(given.team(A).champion), abs=1e-12)


@pytest.mark.parametrize(
    ("of", "how", "error", "why"),
    [
        ("moved", {"team": A}, ValueError, "moved takes no team"),
        ("games", {"back": 3}, ValueError, "games takes no back"),
        ("why", {}, ValueError, "why needs a team"),
        ("asked", {}, ValueError, "asked needs a question"),
        ("other", {}, KeyError, "no insight called"),
        ("moved", {"since": WAS, "back": 2}, ValueError, "and not both"),
        ("moved", {"back": 0}, ValueError, "whole number of days"),
        ("moved", {"since": "2026-12-01T00:00:00Z"}, ValueError, "must be earlier"),
        ("moved", {"top": 0}, ValueError, "top is a whole number"),
        ("why", {"team": A, "what": "wins"}, KeyError, "nothing a team's chance is told of"),
        ("games", {"days": 400}, ValueError, "from 1 to 366"),
        ("moved", {"at": "now"}, Unsupported, "no prediction can be asked"),
    ],
)
def test_what_it_does_not_take_is_refused(app, s, of, how, error, why):
    with pytest.raises(error, match=why):
        insight(app, s, of, **how)


@pytest.mark.parametrize("sport", ["soccer", "tennis", "football"])
def test_every_sport_answers_or_says_why_not(tmp_path, sport):
    app = Application(places.invented(tmp_path, (sport,)), patience=None)
    s = app.select({"sport": sport, "draws": 400})
    if sport == "football":
        with pytest.raises(Unsupported, match="no football competition"):
            insight(app, s, "games")
        return
    team = app.world(s).before.competition.ids[0]
    why = insight(app, s, "why", team=team, back=7)
    assert why["by"] == pytest.approx(sum(p["by"] for p in why["kinds"]) + why["left"], abs=1e-12)
    said = insight(app, s, "asked", question=f"chance of champion({team})", back=7)["rows"][0]
    assert said["by"] == pytest.approx(why["by"], abs=1e-12)
    for of, more in (("games", {}), ("together", {"team": team})):
        try:
            d = insight(app, s, of, days=30, **more)
        except Unsupported as left:
            assert "start in those days" in str(left) or "starts in those days" in str(left)
            continue
        listed = d["games"] if of == "games" else [
            r for k in ("raise", "lower", "beyond") for x in d[k] for r in x["results"]]  # fmt: skip
        # Only a game of the table can end with no winner and still have been played.
        drawn = [g for g in listed if of == "games" and len(g["ways"]) == 3]
        assert all(g["table"] for g in drawn) or sport == "tennis"
        assert listed or of == "together"


def test_of_what_was_published(night):
    """Two predictions of one watch, each by the seasons it was published with."""
    folder = night["top"] / "watch"
    place = _opener(published.latest(folder, night["top"] / "insight-pin"))
    app = Application([place], watch=folder, opener=_opener, patience=None)
    s = app.select({})
    d = insight(app, s, at="now")
    kept = {r["available"]: r["answers"]["season"]["simulation"] for r in night["watch"].made()
            if r["answers"]["season"].get("simulation")}  # fmt: skip
    for side in (d["now"], d["was"]):
        assert kept[side["published"]] == side["simulation"]
    gap = instant(d["now"]["published"]) - instant(d["was"]["published"])
    assert gap >= timedelta(days=1) or d["was"]["published"] == min(kept)
    # Its two games were listed under the schedule's names then, and the listing's since.
    assert d["why"] is None and {r["game"] for r in d["results"]} == {"9006", "9011"}
    assert all(0 < r["chance"] < 1 for r in d["results"])
    w = insight(app, s, "why", at="now", team=C)
    assert w["renamed"] == 2 and {p["game"] for p in w["parts"] if p["game"]} == {"9006", "9011"}
    first = min(kept)
    with pytest.raises(Unsupported, match="no earlier prediction simulated the season"):
        insight(app, s, at=first)
    early = insight(app, s, "games", at=first)
    assert early["now"]["simulation"] == kept[first]
    # Set against the last there was by a time, or the first there is where none was.
    times = sorted(kept)
    for want in (times[len(times) // 2], times[1]):
        since = stamp(instant(want) + timedelta(seconds=1))
        assert insight(app, s, at="now", since=since)["was"]["published"] == max(
            t for t in times if t <= since)  # fmt: skip
    assert insight(app, s, at="now", back=300)["was"]["published"] == first
    # Its next game is the same one, under the schedule's name in the morning and its own at six.
    a = insight(app, s, "asked", at="2026-11-04T18:00:00Z", since="2026-11-04T11:00:00Z",
                question="average of wins(corran, next(1))")  # fmt: skip
    (r,) = a["rows"]
    assert [x[0]["games"][0]["game"] for x in r["reads"]] == ["game-06", "9006"]
    assert r["by"] is not None and r["why"] is None
    # The same over the wire, and the page knows the part.
    code, _, body = respond(app, "/api/insight", {"of": "moved", "at": "now"})
    assert code == 200 and json.loads(body)["data"]["moves"] == json.loads(json.dumps(d["moves"]))
    code, _, body = respond(
        app,
        "/api/insight",
        {"of": "together", "at": "now", "team": "corran", "size": "2", "top": "1", "days": "7"},
    )
    assert code == 200 and json.loads(body)["data"]["size"] == 2
    page = respond(app, "/", {})[2]
    for text in ('["insight","Insight"]', "Unusual moves", "surfaced(me)"):
        assert text in page
