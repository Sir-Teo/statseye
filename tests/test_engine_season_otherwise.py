"""Another history: a result that went another way, beside the season that was."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_challenge import all_of, rows, week
from test_engine_season_travel import (
    DRAWS,
    Wall,
    ahead,
    bare,
    canonical,
    four,
    instant,
    noons,
    real,
    refused,
    renamed,
    say,
    seen,
    soccer,
    stamp,
    travel,
    until,
)

from statseye.engine.season import otherwise as module
from statseye.engine.season import server, settle
from statseye.engine.season.application import Application
from statseye.engine.season.change import SeasonComparison, replay, rewritten
from statseye.engine.season.dashboard import _asked, _share
from statseye.engine.season.places import exhibit
from statseye.engine.season.snapshot import Result
from statseye.engine.season.travel import Traveller, questions, table
from statseye.engine.season.views import _told

assert four and soccer and real


@pytest.fixture(scope="module")
def tennis(tmp_path_factory):
    return exhibit(tmp_path_factory.mktemp("tennis") / "tennis.sqlite", "tennis")


def turned(f, score=False):
    """A result the other way round."""
    if score:
        return {"home": f.result.away, "away": f.result.home, "rewrite": True}
    return {"winner": f.away if f.result.winner > 0 else f.home, "rewrite": True}


def over(season, team=None):
    held = [
        f for f in season.fixtures if f.status == "settled" and (team is None or team in f.sides)
    ]
    return sorted(held, key=lambda f: (f.starts, f.id))


def chosen(app, cutoff, games, *, score=False, draws=DRAWS):
    force = {f.id: turned(f, score) for f in games}
    return app.select({"cutoff": stamp(cutoff), "draws": draws, "scenario": {"force": force}})


def noon(place, *days):
    return [instant(x) for x in noons(place, *days)]


# Both seasons at every moment.


@pytest.mark.parametrize("sport", ["four", "soccer"])
def test_every_moment_is_what_the_season_says_on_its_own(sport, request):
    """With the change and without it, as asked of that day alone, from the same draws."""
    place = request.getfixturevalue(sport)
    app, (cutoff,) = Application([place]), noon(place, 20)
    team = place.records.competition.ids[0]
    game = over(place.read(cutoff).season, team)[0]
    told = app.answer("otherwise", chosen(app, cutoff, [game]), team=team)["data"]
    what = told["what"]
    assert len(told["stops"]) >= 3 and told["stops"][-1]["at"] == stamp(cutoff)
    for x in told["stops"]:
        fresh = Application([place])
        plain = fresh.world(fresh.select({"cutoff": x["at"], "draws": DRAWS})).future
        with_ = fresh.world(chosen(fresh, instant(x["at"]), [game])).future
        event = _asked(with_, team)[what]
        assert x["simulation"] == with_.id and x["put"] == 1
        assert x["was"] == plain.estimate(event).probability
        assert x["now"] == with_.estimate(event).probability
        both = SeasonComparison(plain, with_).probability(event)
        assert (x["change"], x["error"]) == (both.delta, both.standard_error)
        assert x["place"] == [next(r["place"] for r in table(f.season) if r["team"] == team)
                              for f in (plain, with_)]  # fmt: skip
    assert any(x["change"] for x in told["stops"])


def test_the_first_moment_is_the_noon_after_it_was_known(four):
    app, (cutoff,) = Application([four]), noon(four, 25)
    season = four.read(cutoff).season
    one, two = over(season)[3], over(season)[9]
    stops, whole = module.moments(app, chosen(app, cutoff, [two, one]), [two.id, one.id])
    known = lambda f: [t for t in app._noons(four, cutoff)  # noqa: E731
                       if four.read(t).season.fixture(f.id).status == "settled"][0]  # fmt: skip
    assert stops[0] == known(one) < whole == known(two) and stops[-1] == cutoff
    told = app.answer("otherwise", chosen(app, cutoff, [two, one]))["data"]
    assert told["whole"] == stamp(whole)
    # A change is put in from when it was known, and not before.
    assert [x["put"] for x in told["stops"]] == [1 if t < whole else 2 for t in stops]


def test_the_moments_are_a_week_apart_back_from_the_last_and_not_too_many(four, real):
    for place, cutoff in ((four, noon(four, 25)[0]), (real, instant("2026-04-13T16:00:00Z"))):
        app = Application([place])
        game = over(place.read(cutoff).season)[0]
        stops, whole = module.moments(app, chosen(app, cutoff, [game]), [game.id])
        assert whole == stops[0] and len(stops) <= module.MOST
        days = {(b - a) / timedelta(days=1) for a, b in zip(stops[1:], stops[2:], strict=False)}
        assert len({round(x / 7) for x in days}) == 1 and all(round(x) % 7 == 0 for x in days)


def test_there_are_never_more_moments_than_are_allowed(soccer):
    app, most = Application([soccer]), 0
    for part in (0.3, 0.45, 0.6, 0.75, 0.9, 1):
        cutoff = soccer.start + (soccer.end - soccer.start) * part
        held = over(soccer.read(cutoff).season)
        for k in (len(held) // 5, len(held) // 2):
            games = [held[0], held[k]]
            stops, whole = module.moments(app, chosen(app, cutoff, games), [f.id for f in games])
            assert stops == sorted(set(stops)) and {stops[0], whole, cutoff} <= set(stops)
            assert len(stops) <= module.MOST
            most = max(most, len(stops))
    assert most == module.MOST


def test_only_what_was_changed_is_different(four):
    app, (cutoff,) = Application([four]), noon(four, 20)
    game = over(four.read(cutoff).season)[4]
    world = app.world(chosen(app, cutoff, [game]))
    was, now = world.before.season, world.future.season
    assert [f.id for f in was.fixtures if f != now.fixture(f.id)] == [game.id]
    told = app.answer("otherwise", world.selection)["data"]
    moved = [r["team"] for r in told["table"]
             if (r["was"]["won"], r["was"]["lost"]) != (r["now"]["won"], r["now"]["lost"])]  # fmt: skip
    assert sorted(moved) == sorted(game.sides)
    assert told["results"] == [{"game": game.id, **turned(game)}]
    assert told["says"] and "against what happened" in told["says"][0]
    assert any("not as it happened" in x for x in told["assumes"])
    # Whoever else it touches, the most first, and only where it is clear.
    others = told["others"]
    assert all(abs(x["change"]) > 3 * x["error"] for x in others)
    assert [abs(x["change"]) for x in others] == sorted(abs(x["change"]) for x in others)[::-1]
    assert told["team"] not in [x["team"] for x in others] and told["moved"] >= len(others)


# Rounds in which others would have met.


def flips(place, *moments, draws=200):
    """Results turned round one at a time, with what followed as it was, and the seasons made."""
    for k in moments:
        app = Application([place])
        cutoff = place.start + (place.end - place.start) * k
        for game in over(place.read(cutoff).season):
            world = app.world(chosen(app, cutoff, [game], draws=draws))
            if not world.refused:
                yield game, world


def meetings(future):
    """Every two teams that meet in a later round of some season, by its stage."""
    stage = {t.key: t.stage for t in future.competition.bracket.ties}
    return {(stage[x.tie], frozenset((x.a, x.b))) for draw in range(future.draws)
            for x in future.path(draw).series if x.a is not None}  # fmt: skip


def test_what_teams_played_that_would_not_have_met_is_left_out_and_named(four):
    """And nothing else is: what two teams did counts wherever the same two meet."""
    season, seen_ = four.read(four.end).season, set()
    for game, world in flips(four, 1, draws=60):
        assert not world.clash
        future, met = world.future, meetings(world.future)
        if not met:  # A tie in the table leaves it open who is where, and that is said instead.
            team = game.home
            assert _told(world, team, "champion")["chance"] is None and not world.apart
            continue
        gone = {f.id for f in season.fixtures} - {f.id for f in future.season.fixtures}
        assert gone == set(world.apart) and game.id not in gone
        for f in over(season):
            if f.stage == "regular":
                assert f.id not in gone
            elif (f.stage, frozenset(f.sides)) not in met:
                assert f.id in gone
            elif f.id in gone:  # The two meet, and it is over between them before that game.
                assert game.stage == f.stage and set(game.sides) == set(f.sides)
        seen_.add((game.stage, bool(gone)))
        notes = [c["fixture"] for c in future.season.changes if c["change"] == "leave out"]
        assert sorted(notes) == sorted(gone)
    assert seen_ == {("regular", True), ("regular", False), ("playoffs", True), ("playoffs", False)}


def test_it_is_told_which_games_are_left_out(four):
    app, season = Application([four]), four.read(four.end).season
    game = next(g for g, w in flips(four, 1, draws=60) if len(w.apart) > 1)
    world = app.world(chosen(app, four.end, [game]))
    told = app.answer("otherwise", world.selection)["data"]
    assert sorted(id for x in told["apart"] for id in x["games"]) == sorted(world.apart)
    for x in told["apart"]:
        assert all(sorted(season.fixture(id).sides) == x["sides"] for id in x["games"])
        assert {season.fixture(id).stage for id in x["games"]} == {x["stage"]}
    assert any(f"{len(world.apart)} later games were played" in x for x in told["assumes"])
    assert app.answer("otherwise", world.selection)["apart"] == list(world.apart)


def test_records_that_do_not_fit_by_themselves_are_still_refused(four):
    """Nothing is left out where nobody changed a result."""
    season = four.read(four.end).season
    game = next(g for g, w in flips(four, 1, draws=60) if w.apart)
    other = Result(-game.result.winner)
    wrong = replace(season, fixtures=tuple(
        replace(f, result=other) if f.id == game.id else f for f in season.fixtures))  # fmt: skip
    app = Application([four])
    future = app.world(app.select({"cutoff": stamp(four.end), "draws": 60})).before
    with pytest.raises(ValueError, match="has no place in the bracket"):
        rewritten(future, wrong)


@pytest.mark.parametrize("sport", ["four", "tennis"])
def test_what_is_settled_in_another_history_is_so_in_all_its_seasons(sport, request):
    """Also where teams met that would not have: what they did then settles nothing."""
    place, n, apart = request.getfixturevalue(sport), 0, 0
    asked = [q["what"] for q in questions(place.records.competition)]
    for _, world in flips(place, 0.8, 1):
        future = world.future
        apart += bool(world.apart)
        for team in future.competition.ids:
            for what in asked:
                came = settle.came_about(future.season, team, what)
                chance = _share(future, _asked(future, team)[what])[0]
                # None is where a tie leaves it open who is at a place, and either would do.
                assert came == "open" or chance in (None, came == "yes"), (team, what, came, chance)
                n += came != "open"
    assert n > 100 and (apart > 10 or sport == "tennis")


def test_whoever_is_asked_about_is_not_among_the_others(soccer):
    app = Application([soccer])
    cutoff = soccer.start + (soccer.end - soccer.start) * 0.9
    games = over(soccer.read(cutoff).season, "brinmouth")[-4:]
    s = chosen(app, cutoff, games, draws=1000)
    world, what = app.world(s), "champion"
    clear = [t for t in world.future.competition.ids if _told(world, t, what).get("clear")]
    assert len(clear) >= 2
    for team in (clear[0], clear[1]):
        told = app.answer("otherwise", s, team=team, what=what)["data"]
        assert told["stops"][-1]["clear"] and told["moved"] == len(clear) - 1
        assert {x["team"] for x in told["others"]} <= set(clear) - {team}


def test_what_is_settled_is_told_of_both_seasons(four):
    app, found = Application([four]), set()
    for game, world in flips(four, 1, draws=60):
        for team in world.future.competition.ids:
            both = {k: settle.came_about(f.season, team, "reaches final")
                    for k, f in (("was", world.before), ("now", world.after))}  # fmt: skip
            if both["was"] != both["now"] and tuple(both.values()) not in found:
                found.add(tuple(both.values()))
                s = chosen(app, four.end, [game], draws=60)
                told = app.answer("otherwise", s, team=team, what="reaches final")["data"]
                assert told["sure"] == both
    assert len(found) >= 2


def _ties(season):
    return {t.key: t.stage for t in season.competition.bracket.ties}


def test_who_is_in_each_round_is_known_from_the_table_and_the_rounds_before(real, four):
    """Of the season as it went: every pair that met, once the round before is over, and no other."""

    def pairs(season):
        ties = _ties(season)
        known = {k: v for k, v in settle._sides(season).items() if None not in v}
        return {(ties[k], frozenset(v)) for k, v in known.items()}, settle._sides(season)

    def met(season):
        return {(f.stage, frozenset(f.sides)) for f in over(season)
                if f.stage in set(_ties(season).values())}  # fmt: skip

    at = lambda day: real.read(instant(f"{day}T16:00:00Z")).season  # noqa: E731
    whole = real.read(real.end).season
    found, _ = pairs(whole)
    assert found == met(whole) and len(found) == 6 + 15
    for day in ("2026-04-13", "2026-04-16", "2026-04-24", "2026-05-12"):
        known, sides = pairs(at(day))
        assert known <= found and met(at(day)) <= known
        assert len(known) < len(found) and None in sum(sides.values(), ())
    assert all(v == (None, None) for v in pairs(at("2026-03-01"))[1].values())
    # Two that are level where the rules do not say who comes first are at no place.
    for _, world in flips(four, 1, draws=20):
        season = world.future.season
        order = [held for o in season.standings().orders.values() for held in o]
        if level := {t for held in order if len(held) > 1 for t in held}:
            first = [v for k, v in settle._sides(season).items() if "final" not in k]
            assert not level & {t for v in first for t in v}
            return
    raise AssertionError("nobody was level")


def test_the_nba_once_another_team_has_the_place(real):
    """Ten of Golden State's defeats turned round: seventh and not tenth, and another play-in."""
    team, cutoff = "1610612744", instant("2026-04-19T16:00:00Z")
    app, season = Application([real]), real.read(cutoff).season
    lost = [f for f in over(season, team) if f.stage == "regular"
            and (f.result.winner > 0) != (f.home == team)][-10:]  # fmt: skip
    s = chosen(app, cutoff, lost)
    world = app.world(s)
    assert len(world.apart) == 1 and season.fixture(world.apart[0]).stage == "play_in"
    places = [next(r["place"] for r in table(f.season) if r["team"] == team)
              for f in (world.before, world.future)]  # fmt: skip
    assert places == [10, 7]
    what = "reaches first_round"
    was, now = (f.estimate(_asked(f, team)[what]).probability for f in (world.before, world.after))
    assert was == 0 < now < 1
    assert settle.came_about(world.before.season, team, what) == "no"
    assert settle.came_about(world.after.season, team, what) == "open"


# With the ratings learned from it as well.


def test_ratings_learned_again_are_those_of_the_changed_results(four):
    app, (cutoff,) = Application([four]), noon(four, 20)
    team = four.records.competition.ids[0]
    game = over(four.read(cutoff).season, team)[2]
    told = app.answer("otherwise", chosen(app, cutoff, [game], score=True), team=team, learn=True)[
        "data"
    ]
    world = app.world(chosen(app, cutoff, [game], score=True))
    season = world.future.season
    own = replay(world.before, season, provider=four.chances(season))
    event = _asked(own, team)[told["what"]]
    last, learned = told["stops"][-1], told["learned"]
    assert learned["value"] == own.estimate(event).probability and learned["simulation"] == own.id
    assert learned["was"] == last["was"] and learned["value"] != last["now"]
    assert learned["change"] == pytest.approx(learned["value"] - learned["was"])
    assert (
        app.answer("otherwise", chosen(app, cutoff, [game]), team=team)["data"]["learned"] is None
    )


def test_no_score_is_made_up_to_learn_from(four, soccer):
    app, (cutoff,) = Application([four]), noon(four, 20)
    game = over(four.read(cutoff).season)[4]
    told = app.answer("otherwise", chosen(app, cutoff, [game]), learn=True)["data"]["learned"]
    assert set(told) == {"refused", "games"} and told["games"] == [game.id]
    assert "Give a score" in told["refused"]
    app, (cutoff,) = Application([soccer]), noon(soccer, 20)
    game = over(soccer.read(cutoff).season)[4]
    told = app.answer("otherwise", chosen(app, cutoff, [game], score=True), learn=True)["data"]
    assert told["learned"] == {"refused": "the chances here are given and not learned from results"}


def test_another_history_is_of_results_that_went_another_way_and_no_more(four):
    app, (cutoff,) = Application([four]), noon(four, 10)
    season = four.read(cutoff).season
    past, next_ = over(season)[2], ahead(season, "corran")[0]
    ask = lambda scenario: app.answer("otherwise", app.select({  # noqa: E731
        "cutoff": stamp(cutoff), "draws": DRAWS, "scenario": scenario}))  # fmt: skip
    refused("no result is changed yet", ask, None)
    refused("a game to come", ask, {"force": {next_.id: {"winner": "corran"}}})
    refused("and no more", ask, {"force": {past.id: turned(past)}, "cancel": [next_.id]})
    refused("", ask, {"force": {"nothing": {"winner": "corran", "rewrite": True}}})
    refused(
        "is not over by then", ask, {"force": {next_.id: {"winner": "corran", "rewrite": True}}}
    )
    refused("is not asked here", app.answer, "otherwise", chosen(app, cutoff, [past]), what="luck")


# In a season that is travelled.


def test_a_changed_result_stays_with_the_round_as_the_clock_goes_on(four, tmp_path):
    at, later = noons(four, 8, 15)
    app = travel(four, at, team="corran", folder=tmp_path)
    game = over(app.at(instant(at)), "corran")[-1]
    told = app.act({"do": "change", "game": game.id, "winner": turned(game)["winner"]})["data"]
    assert told["changes"] == {game.id: turned(game)}
    s = app.select({"draws": DRAWS, "scenario": {"force": told["changes"]}})
    refused("a forecast is shown once you have given", app.answer, "otherwise", s)
    say(app)
    one = app.answer("otherwise", s, team="corran")["data"]
    app.act({"do": "advance", "to": later})
    say(app)
    assert seen(app)["changes"] == {game.id: turned(game)}
    s = app.select({"draws": DRAWS, "scenario": {"force": seen(app)["changes"]}})
    two = app.answer("otherwise", s, team="corran")["data"]
    assert two["whole"] == one["whole"] and two["stops"][-1]["at"] == later
    (same,) = [x for x in two["stops"] if x["at"] == at]
    assert same == next(x for x in one["stops"] if x["at"] == at)
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.rounds == app.rounds and seen(again) == seen(app)
    # Begun again, everything is as it was.
    app.act({"do": "reset"})
    assert app.round.changes == {} and app.rounds[0].changes == {game.id: turned(game)}


def test_gone_back_it_is_not_told_what_was_changed_later(four):
    at, later = noons(four, 4, 12)
    app = travel(four, at, team="corran")
    say(app)
    app.act({"do": "advance", "to": later})
    say(app)
    known = {f.id for f in over(app.at(instant(at)))}
    game = next(f for f in over(app.at(instant(later)))[::-1] if f.id not in known)
    app.act({"do": "change", "game": game.id, "winner": turned(game)["winner"]})
    app.act({"do": "rewind", "to": at})
    assert seen(app)["changes"] == {} and "rewrite" not in json.dumps(seen(app))
    app.act({"do": "advance", "to": later})
    assert seen(app)["changes"] == {game.id: turned(game)}


def test_only_a_game_that_is_over_is_changed_and_into_something_else(four, soccer):
    (at,) = noons(four, 8)
    app = travel(four, at, team="corran")
    season = app.at(instant(at))
    game, next_ = over(season, "corran")[-1], ahead(season, "corran")[0]
    won = game.home if game.result.winner > 0 else game.away
    other = turned(game)["winner"]
    n = len(app.journal.steps)
    for step, why in (
        ({"game": next_.id, "winner": "corran"}, "only a game that is over"),
        ({"game": "nothing", "winner": "corran"}, "only a game that is over"),
        ({"game": game.id}, "who won it, or the score"),
        ({"game": game.id, "winner": other, "home": 1, "away": 0}, "who won it, or the score"),
        ({"game": game.id, "winner": won}, "that is how it went"),
        (
            {"game": game.id, "home": game.result.home, "away": game.result.away},
            "that is how it went",
        ),
        ({"game": game.id, "home": 90, "away": "x"}, "two whole numbers"),
        ({"game": game.id, "home": 90}, "two whole numbers"),
        ({"game": game.id, "home": 90, "away": 90}, "does not end level"),
        ({"game": game.id, "winner": "draw"}, "does not end level"),
        ({"game": game.id, "winner": "nobody"}, ""),
    ):
        refused(why, app.act, {"do": "change", **step})
    outside = next(t for t in season.competition.ids if t not in game.sides)
    refused("", app.act, {"do": "change", "game": game.id, "winner": outside})
    refused("that is as it was", app.act, {"do": "restore", "game": game.id})
    refused("that is as it was", app.act, {"do": "restore"})
    assert len(app.journal.steps) == n
    app.act({"do": "change", "game": game.id, "winner": other})
    score = {"home": game.result.away, "away": game.result.home}
    told = app.act({"do": "change", "game": game.id, **score})["data"]["changes"]
    assert told == {game.id: {**score, "rewrite": True}}
    second = over(season)[0]
    app.act({"do": "change", "game": second.id, "winner": turned(second)["winner"]})
    left = app.act({"do": "restore", "game": game.id})["data"]["changes"]
    assert left == {second.id: turned(second)}  # The other one stays as it is.
    assert app.act({"do": "restore"})["data"]["changes"] == {}
    # A league has draws.
    (at,) = noons(soccer, 8)
    app = travel(soccer, at)
    game = next(f for f in over(app.at(instant(at))) if f.result.winner)
    told = app.act({"do": "change", "game": game.id, "winner": "draw"})["data"]
    assert told["draws"] and told["changes"] == {game.id: {"winner": None, "rewrite": True}}
    assert app.act({"do": "restore"})["data"]["changes"] == {}


def test_a_changed_game_is_the_same_one_under_another_name(four, tmp_path):
    at, then, later = noons(four, 8, 10, 14)
    app = travel(renamed(four, tmp_path, instant(then)), at, team="corran")
    game = over(app.at(instant(at)), "corran")[-1]
    app.act({"do": "change", "game": game.id, "winner": turned(game)["winner"]})
    say(app)
    app.act({"do": "advance", "to": later})
    say(app)
    told = seen(app)["changes"]
    assert told == {f"r-{game.id}": turned(game)}
    s = app.select({"draws": DRAWS, "scenario": {"force": told}})
    both = app.answer("otherwise", s, team="corran")["data"]
    assert [x["put"] for x in both["stops"]] == [1] * len(both["stops"])
    assert not any("refused" in x for x in both["stops"])
    app.act({"do": "change", "game": f"r-{game.id}", "home": 70, "away": 100 if game.away ==
             turned(game)["winner"] else 60})  # fmt: skip
    assert list(app.round.changes) == [game.id]  # It is changed, and not a second one put in.
    assert app.act({"do": "restore", "game": f"r-{game.id}"})["data"]["changes"] == {}


def test_nothing_that_is_put_in_is_graded(four):
    """What was predicted, what came of it and every score are the same with a change and without."""
    at, later = noons(four, 4, 11)
    told = []
    for change in (False, True):
        app = week(four, at, team="corran", wall=Wall())
        all_of(app, 0.7)
        app.act({"do": "advance", "to": later})
        all_of(app, 0.4)
        if change:
            for f in over(app.at(instant(later)))[-6:]:
                app.act({"do": "change", "game": f.id, "winner": turned(f)["winner"]})
            assert len(seen(app)["changes"]) == 6
        plain = {k: v for k, v in seen(app).items() if k not in ("changes", "after")}
        told.append([bare(plain), bare(seen(app, "reveal")), rows(seen(app))])
    assert canonical(told[0][:2]) == canonical(told[1][:2])
    scores = [[x["score"] for x in t[2].values()] for t in told]
    assert scores[0] == scores[1] and any(scores[0])


@pytest.mark.parametrize("sport", ["four", "soccer"])
def test_another_history_holds_nothing_of_what_came_later(sport, request, tmp_path):
    place = request.getfixturevalue(sport)
    at, later = noons(place, 11, 18)
    less = until(place, instant(later), tmp_path / "less.sqlite")
    team, told = place.records.competition.ids[1], []
    for p in (place, less):
        app = travel(p, at, team=team, wall=Wall())
        say(app)
        app.act({"do": "advance", "to": later})
        say(app)
        game = over(app.at(instant(later)), team)[1]
        app.act({"do": "change", "game": game.id, "winner": turned(game)["winner"]})
        s = app.select({"draws": DRAWS, "scenario": {"force": seen(app)["changes"]}})
        told.append([bare(seen(app)), bare(app.answer("otherwise", s, team=team)["data"])])
    assert canonical(told[0]) == canonical(told[1])


# As it is served and shown.


def test_it_is_served_and_learning_is_asked_for_by_one_word(four):
    app, (cutoff,) = Application([four]), noon(four, 20)
    s = chosen(app, cutoff, [over(four.read(cutoff).season)[4]], score=True)
    ask = {"s": json.dumps(s.to_dict())}
    status, _, text = server.respond(app, "/api/otherwise", [*ask.items(), ("learn", "1")])
    assert status == 200 and json.loads(text)["data"]["learned"]["value"] is not None
    status, _, text = server.respond(app, "/api/otherwise", list(ask.items()))
    assert status == 200 and json.loads(text)["data"]["learned"] is None
    status, _, text = server.respond(app, "/api/otherwise", [*ask.items(), ("learn", "yes")])
    assert status == 422 and "learn is 1 or 0" in text


def test_the_page_says_that_nobody_can_know():
    page = server.shell()
    assert "nobody can say what would have happened, so it is never graded" in page
    assert (
        "Who was hurt, who was traded and how good a team is taken to be are as they were." in page
    )
