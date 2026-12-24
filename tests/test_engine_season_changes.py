"""Conditions, scenarios and proofs, each against every way the games can go."""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import product

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_season_simulation import (
    BEST_OF_SEVEN,
    DAY,
    DONE,
    FAIR,
    PLAYED,
    ROUND,
    TEAMS,
    UNEVEN,
    D,
    Z,
    by_hand,
    league,
    semis,
    toy,
)

from statseye.engine.future import Unsupported
from statseye.engine.season import (
    Competition,
    Law,
    Listing,
    Margins,
    Matrix,
    Ranking,
    Result,
    Strengths,
    Team,
    explain_change,
    freeze,
    synthetic,
)

MATRIX = Matrix(UNEVEN, neutral="average")


def test_given_is_the_seasons_in_which_it_happened():
    exact = league().simulate(exact=True, provider=MATRIX)
    ant, dog = exact.team("ANT"), exact.team("DOG")
    ways = list(by_hand(UNEVEN))
    kept = [(w, s) for w, s in ways if w.count("ANT") >= 2]
    held = exact.given(ant.wins >= 2)
    share = sum(s for _, s in kept)
    assert held.retained == pytest.approx(share, abs=1e-12)
    want = sum(s for w, s in kept if w.count("DOG") == 0) / share
    assert held.probability(dog.wins == 0) == pytest.approx(want, abs=1e-12)
    again = held.given(dog.wins == 0)
    assert again.conditions == ("ANT wins >= 2", "DOG wins == 0")
    assert again.retained == pytest.approx(want) and again.probability(ant.wins >= 2) == 1
    assert len({exact.id, held.id, again.id}) == 3
    # Impossible where every outcome was looked at, and only unseen where some were.
    with pytest.raises(Unsupported, match="impossible: no way the season can go has it"):
        exact.given((ant.wins == 3) & (dog.wins == 3))
    sampled = league().simulate(400, seed=1, provider=MATRIX)
    with pytest.raises(Unsupported, match="does not show that it is impossible") as why:
        sampled.given(sampled.team("ANT").wins == 4)
    assert "none of 400 seasons" in str(why.value)
    some = sampled.given(sampled.team("ANT").wins >= 2)
    count = round(sampled.probability(sampled.team("ANT").wins >= 2) * 400)
    assert some.effective_draws == pytest.approx(count) and some.draws == 400
    assert some.estimate(some.team("DOG").wins == 0).draws == count
    with pytest.raises(Unsupported, match="whole sample"):
        some.extend(800)


def test_the_branches_of_a_game_put_the_chance_together_again():
    future = league(rules=toy(bracket=semis())).simulate(exact=True, provider=MATRIX)
    target = future.team("ANT").wins >= 2
    found = future.leverage(target)
    assert sorted(x.fixture for x in found) == [f"g{i}" for i in range(6)]
    for lever in found:
        assert lever.recovered == pytest.approx(lever.baseline, abs=1e-12)
        i = int(lever.fixture[1])
        for branch in lever.branches:
            inside = [(w, s) for w, s in by_hand(UNEVEN) if w[i] == branch.winner]
            share = sum(s for _, s in inside)
            assert branch.chance == pytest.approx(share, abs=1e-12)
            assert branch.then == pytest.approx(
                sum(s for w, s in inside if w.count("ANT") >= 2) / share, abs=1e-12
            )
    # A count of one team's wins turns on its own games only, and in order of how far.
    assert {x.fixture for x in found[:3]} == {"g0", "g2", "g4"}
    assert [x.moves for x in found] == sorted((x.moves for x in found), reverse=True)
    assert all(x.moves < 1e-12 and not x.clear for x in found[3:])
    # A place in the table turns on other teams' games too.
    others = {x.fixture: x.swing for x in future.leverage(future.team("ANT").seed == 1)}
    assert max(abs(others[g]) for g in ("g1", "g3", "g5")) > 0.001
    assert len(future.leverage(target, top=2)) == 2
    assert json.loads(json.dumps(found[0].to_dict()))["method"] == "conditional"
    with pytest.raises(Unsupported, match="not one of the games still to come"):
        future.leverage(target, fixtures=["g9"])


def test_sampled_leverage_finds_the_exact_swing():
    season = league(rules=toy(bracket=semis()))
    exact, sampled = (
        season.simulate(exact=True, provider=MATRIX),
        season.simulate(60_000, seed=8, provider=MATRIX),
    )
    target = exact.team("ANT").wins >= 2
    want = {x.fixture: x.swing for x in exact.leverage(target)}
    for lever in sampled.leverage(target):
        assert abs(lever.swing - want[lever.fixture]) < Z * lever.error
        assert lever.recovered == pytest.approx(lever.baseline, abs=1e-12)


def test_learning_a_result_is_not_the_same_as_making_it():
    """They agree where games tell nothing of each other. A win is news where strengths are drawn."""
    season = league(rules=toy(bracket=semis()))
    plain = season.simulate(30_000, seed=8, provider=MATRIX)
    target = plain.team("ANT").wins >= 2
    (told,), (put,) = (
        plain.leverage(target, fixtures=["g0"]),
        plain.leverage(target, fixtures=["g0"], intervene=True),
    )
    assert put.method == "intervention" and put.error < told.error
    assert abs(told.swing - put.swing) < Z * told.error
    unsure = Strengths(dict.fromkeys(TEAMS, 0.0), home=0, sd=12, error=dict.fromkeys(TEAMS, 12))
    drawn = season.simulate(30_000, seed=8, provider=unsure)
    target = drawn.team("ANT").wins >= 2
    (told,), (put,) = (
        drawn.leverage(target, fixtures=["g0"]),
        drawn.leverage(target, fixtures=["g0"], intervene=True),
    )
    assert told.swing - put.swing > 10 * told.error
    with pytest.raises(ValueError, match="name the fixtures"):
        drawn.leverage(target, intervene=True)
    with pytest.raises(Unsupported, match="before any condition"):
        drawn.given(target).leverage(target, fixtures=["g0"], intervene=True)


@pytest.mark.parametrize("provider", [MATRIX, Margins(MATRIX, sd=12), PLAYED])
def test_a_forced_result_changes_that_game_and_what_follows_from_it(provider):
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    put = season.scenario(force={"g0": "BEE"})
    assert put.id != season.id and put.changes[0]["change"] == "force"
    before, after = (s.simulate(4000, seed=5, provider=provider) for s in (season, put))
    held = [f._outcome(0) for f in (before, after)]
    assert (held[1] == -1).all() and 0 < (held[0] == -1).mean() < 1
    for k in range(1, 6):
        assert np.array_equal(before._outcome(k), after._outcome(k))
    same = held[0] == -1
    if not provider.scores:
        # Where it would have gone that way anyway, nothing at all is different.
        for name in ("wins", "seed", "winner", "length"):
            assert np.array_equal(before._held[name][same], after._held[name][same])
    else:
        assert (after._held["margin"].sum(1) == 0).all()
        assert (after._held["margin"][:, 1] - before._held["margin"][:, 1])[~same].min() > 0
    change = before.compare(after)
    assert change.paired and "1 results are put in" in str(after.provenance()["assumptions"])
    ant = change.mean(before.team("ANT").wins)
    assert ant.delta == pytest.approx(-(held[0] == 1).mean()) and ant.standard_error < 0.01
    table = change.table()
    assert set(table) == set(TEAMS) and sum(c.delta for c in table.values()) == pytest.approx(
        0, abs=2e-3
    )
    body = json.loads(json.dumps(change.summary()))
    assert body["paired"] and body["changes"][0]["fixture"] == "g0"


def test_a_forced_margin_is_the_one_the_provider_gives_a_win():
    """The margins of a game put in are those of the games that went that way by themselves."""
    season = league(done=(), games=3)
    season_two = season.scenario(force={"g0": "ANT"})
    for provider in (Margins(MATRIX, sd=12), PLAYED):
        before, after = (
            s.simulate(20_000, seed=5, provider=provider) for s in (season, season_two)
        )
        one = before._held["margin"][before._outcome(0) == 1][:, 1]
        two = after._held["margin"][:, 1]
        # BEE's whole margin has one game in it that is now always lost.
        assert abs(one.mean() - two.mean()) < (1.0 if provider is not PLAYED else 3.0)
    whole = season.scenario(force={"g0": Result.score(130, 90)})
    held = whole.simulate(50, provider=Margins(MATRIX, sd=12))
    assert {r.margin for f, r in [held.path(d).games[0] for d in range(9)] if f.id == "g0"} <= {
        40,
        None,
    }
    assert held.path(0).upto(1).fixture("g0").result.margin == 40


def test_history_is_rewritten_only_when_that_is_said():
    season = league(("ANT",))
    with pytest.raises(Unsupported, match="g0 is settled. counterfactual=True"):
        season.scenario(force={"g0": "BEE"})
    other = season.scenario(force={"g0": "BEE"}, counterfactual=True)
    assert other.fixture("g0").result == Result(-1) and other.fixture("g0").basis == "hypothetical"
    assert other.changes[0]["change"] == "rewrite" and season.fixture("g0").result.winner == 1
    assert other.simulate(exact=True, provider=FAIR).team("ANT").wins.mean() == 1
    for how, why in (
        (dict(force={"g1": "ANT"}), "does not play"),
        (dict(force={"g1": None}), "does not end level"),
        (dict(move={"g1": D - DAY}), "before the cutoff"),
        (dict(duration_games=3), "how long players"),
        (dict(), "say what to change"),
    ):
        with pytest.raises(ValueError, match=why):
            season.scenario(**how)
    with pytest.raises(Unsupported, match="cannot be moved"):
        season.scenario(move={"g0": D + DAY * 30})
    with pytest.raises(Unsupported, match="cannot be called off"):
        season.scenario(cancel=["g0"])
    moved = season.scenario(move={"g1": D + 40 * DAY}, cancel=["g2"])
    assert moved.remaining[-1].id == "g1" and moved.audit().ready
    assert moved.simulate(exact=True, provider=FAIR).rows == 16
    # One change after another keeps both.
    twice = moved.scenario(force={"g3": "DOG"})
    assert [c["change"] for c in twice.changes] == ["move", "cancel", "force"]


def test_a_player_out_takes_what_was_said_from_the_games_said():
    rosters = {"ANT": ["jo", "al"], "BEE": ["cy"]}
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    season = freeze(toy(bracket=semis()), listings, D, rosters=rosters)
    worth = Strengths(dict.fromkeys(TEAMS, 0.0), home=2, sd=12, players={"jo": 6, "cy": 3})
    out = season.scenario(unavailable=["jo"], duration_games=2)
    assert out.changes[0]["fixtures"] == ["g0", "g2"] and not out.changes[0]["later_rounds"]
    before, after = (s.simulate(8000, seed=3, provider=worth) for s in (season, out))
    for k in range(6):
        same = np.array_equal(before._outcome(k), after._outcome(k))
        assert same == (k not in (0, 2)), k
    lost = before.compare(after).mean(before.team("ANT").wins)
    # Two games at six points worse: chance falls from phi(2/12) to phi(-4/12) in each.
    from statseye.engine.season.providers import phi

    assert abs(lost.delta - 2 * (phi(-4 / 12) - phi(2 / 12))) < Z * lost.standard_error
    # For good, it reaches the rounds after the table too.
    gone = season.scenario(unavailable=["jo", "cy"])
    assert [c["later_rounds"] for c in gone.changes] == [True, True]
    held = gone.simulate(10, provider=worth)
    assert held.plan.chances("late", True)[0, 2] == pytest.approx(phi(-6 / 12))
    assert held.plan.chances("late", True)[0, 1] == pytest.approx(phi(-3 / 12))
    with pytest.raises(Unsupported, match="does not say what a game is without jo"):
        out.simulate(10, provider=FAIR)
    with pytest.raises(Unsupported, match="nothing says what ANT loses without al"):
        season.scenario(unavailable=["al"]).simulate(10, provider=worth)
    with pytest.raises(Unsupported, match="on 0 rosters"):
        season.scenario(unavailable=["zed"])
    with pytest.raises(Unsupported, match="3 games left in the table, not 20"):
        season.scenario(unavailable=["jo"], duration_games=20)
    named = season.scenario(unavailable={"zed": "DOG"})
    assert named.changes[0]["team"] == "DOG"


def test_a_player_put_out_twice_is_out_once():
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    season = freeze(toy(bracket=semis()), listings, D, rosters={"ANT": ["jo", "al"]})
    worth = Strengths(dict.fromkeys(TEAMS, 0.0), home=2, sd=12, players={"jo": 6, "al": 1})
    once = season.scenario(unavailable=["jo"])
    one = once.simulate(500, seed=3, provider=worth)
    for again in (season.scenario(unavailable=["jo"], duration_games=1), once):
        two = again.scenario(unavailable=["jo"]).simulate(500, seed=3, provider=worth)
        assert two.plan.missing == one.plan.missing
        assert two.plan.laws[0].wins() == one.plan.laws[0].wins()
        assert np.array_equal(
            two.plan.chances("late", True), one.plan.chances("late", True), equal_nan=True
        )
        assert np.array_equal(two._held["winner"], one._held["winner"])
    both = once.scenario(unavailable=["al"]).simulate(10, provider=worth)
    assert both.plan.missing[None] == {"ANT": ("jo", "al")}


def test_the_next_games_of_somebody_out_are_known_or_it_is_refused():
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    rosters = {"ANT": ["jo"], "BEE": ["cy"]}
    worth = Strengths(dict.fromkeys(TEAMS, 0.0), home=2, sd=12, players={"jo": 6, "cy": 3})
    # Put off, and still listed with the date it had.
    late = replace(listings[4], starts=D - DAY, status="postponed")
    season = freeze(toy(), [*listings[:4], late, listings[5]], D, rosters=rosters)
    why = "g4 has no start time, so which games of ANT come next is not known"
    with pytest.raises(Unsupported, match=why):
        season.scenario(unavailable=["jo"], duration_games=1)
    with pytest.raises(Unsupported, match=why):
        season.simulate(10, provider=worth).team("ANT").next_games(1)
    # With a date it can be answered, and so can what does not hang on the order.
    out = season.scenario(unavailable=["jo"], duration_games=1, move={"g4": D + 9 * DAY})
    assert out.changes[-1]["fixtures"] == ["g0"]
    assert season.scenario(unavailable=["cy"], duration_games=1).changes[0]["fixtures"] == ["g0"]
    assert len(season.scenario(unavailable=["jo"]).changes[0]["fixtures"]) == 3
    # Put off to a date to come, it is known when it is.
    dated = freeze(toy(), [*listings[:4], replace(late, starts=D + DAY / 2), listings[5]], D,
                   rosters=rosters)  # fmt: skip
    assert dated.scenario(unavailable=["jo"], duration_games=1).changes[0]["fixtures"] == ["g4"]
    # Nor is it known after a game that nobody has told the end of.
    lost = freeze(toy(), listings, D + 2 * DAY, rosters=rosters)
    with pytest.raises(Unsupported, match="g0 has no result on record, so which games of ANT"):
        lost.scenario(unavailable=["jo"], duration_games=1)


def test_it_is_said_that_an_absence_changes_nothing_in_a_game_under_way():
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    listings[0] = replace(listings[0], starts=D, status="started")
    season = freeze(toy(), listings, D, rosters={"ANT": ["jo"], "CAT": ["cy"]})
    worth = Strengths(dict.fromkeys(TEAMS, 0.0), home=2, sd=12, players={"jo": 6, "cy": 3})
    how = dict(seed=1, provider=worth, live={"g0": 0.5})
    before = season.simulate(500, **how)
    after = season.scenario(unavailable=["jo"], duration_games=1).simulate(500, **how)
    assert np.array_equal(before._held["outcome"], after._held["outcome"])
    told = [a for a in after.provenance()["assumptions"] if "somebody out" in a]
    assert told == [
        "one of those games has somebody out. That changes nothing there, as the chance supplied "
        "already stands for whoever is playing"
    ]
    other = season.scenario(unavailable=["cy"], duration_games=1).simulate(10, **how)
    for future in (before, other):
        assert not any("somebody out" in a for a in future.provenance()["assumptions"])
    # So it is in a later round, for somebody who is out for good.
    done = [replace(x, starts=D - DAY, status="final", result=Result.score(100, 90 - i))
            for i, x in enumerate(listings)]  # fmt: skip
    late = Listing(source="m", id="p", home="ANT", away="DOG", starts=D, stage="late",
                   status="started")  # fmt: skip
    season = freeze(toy(bracket=semis()), [*done, late], D, rosters={"ANT": ["jo"], "BEE": ["cy"]})
    for who, said in (("jo", 1), ("cy", 0)):
        plan = season.scenario(unavailable=[who]).simulate(10, **{**how, "live": {"p": 0.5}}).plan
        assert sum("somebody out" in a for a in plan.assumptions) == said


def test_the_chance_shown_of_a_game_is_the_one_it_is_played_with():
    """Whoever is missing, whatever was put in and however far it has gone."""
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    season = freeze(toy(bracket=semis()), listings, D, rosters={"ANT": ["jo"], "BEE": ["cy"]})
    rated = {"ANT": 4.0, "BEE": 1.0, "CAT": 0.0, "DOG": -5.0}
    worth = Strengths(rated, home=2, sd=12, players={"jo": 9, "cy": 3})
    scenario = season.scenario(
        force={"g1": "DOG", "g3": Result.score(91, 80)}, unavailable=["jo"], duration_games=2
    )
    plain, held = (s.simulate(20_000, seed=3, provider=worth) for s in (season, scenario))
    for future in (plain, held):
        for k, f in enumerate(future.plan.games):
            law, shown = future.plan.ends(f.id), future._outcome(k)
            for way in (1, 0, -1):
                right = float(law.chance[law.winner == way].sum())
                spread = Z * (right * (1 - right) / 20_000) ** 0.5
                assert abs((shown == way).mean() - right) <= spread, (f.id, way)
    sure = {"g1": -1, "g3": 1}
    for k in range(6):
        id = f"g{k}"
        before, after = plain.plan.ends(id).wins(), held.plan.ends(id).wins()
        if id in sure:
            assert after == (sure[id] > 0) and 0 < before < 1
        else:
            # Without jo the first two games of ANT are others, and no other game is.
            assert (after < before - 0.1) if id in ("g0", "g2") else after == before
    assert held.plan.ends("g3").margin.tolist() == [11]
    with pytest.raises(Unsupported, match="called off"):
        season.scenario(cancel=["g5"]).simulate(10, provider=worth).plan.ends("g5")
    # Where every season draws its own strengths no one chance is right, but what was put in is.
    drawn = Strengths(rated, home=2, sd=12, error=dict.fromkeys(TEAMS, 5.0), players={"jo": 9})
    plan = scenario.simulate(10, provider=drawn).plan
    assert [plan.ends(id).wins() for id in sure] == [0, 1]
    with pytest.raises(Unsupported, match="drawn anew"):
        plan.ends("g0")


def test_the_chance_shown_of_a_later_round_is_the_one_it_is_played_with():
    rosters = {"ANT": ["jo"], "BEE": ["cy"]}
    listings = [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=D - (i + 1) * DAY,
                result=Result.score(100, 90 - i))
        for i, (a, b) in enumerate(ROUND)
    ]  # fmt: skip
    pairs = [("ANT", "DOG"), ("BEE", "CAT"), ("CAT", "BEE"), ("DOG", "ANT")]
    listings += [
        Listing(source="m", id=f"p{i}", home=a, away=b, starts=D + (i + 1) * DAY, stage="late",
                neutral=i == 1)
        for i, (a, b) in enumerate(pairs)
    ]  # fmt: skip
    season = freeze(toy(bracket=semis()), listings, D, rosters=rosters)
    rated = {"ANT": 4.0, "BEE": 1.0, "CAT": 0.0, "DOG": -5.0}
    worth = Strengths(rated, home=2, sd=12, players={"jo": 9, "cy": 3})
    whole, gone = (
        s.simulate(10, provider=worth).plan for s in (season, season.scenario(unavailable=["jo"]))
    )
    for i, (a, b) in enumerate(pairs):
        for plan in (whole, gone):
            table = plan.chances("late", i == 1)
            assert plan.ends(f"p{i}").wins() == table[TEAMS.index(a), TEAMS.index(b)]
        change = gone.ends(f"p{i}").wins() - whole.ends(f"p{i}").wins()
        assert change < -0.1 if a == "ANT" else change > 0.1 if b == "ANT" else change == 0
    forced = season.scenario(force={"p0": "DOG"}).simulate(10, provider=worth).plan
    assert forced.ends("p0").wins() == 0 and forced.ends("g0").wins() == 1


def test_why_a_chance_changed_between_two_dates():
    rules = toy(bracket=semis())
    first = league(rules=rules).simulate(5000, seed=2, provider=Margins(MATRIX, sd=12))
    week = league(("BEE", "CAT"), rules=rules, cutoff=D + 2.5 * DAY)
    week = week.scenario(move={"g5": D + 30 * DAY})
    from dataclasses import replace

    week = replace(week, changes=(), rosters={"ANT": ["jo"]})
    provider = Margins(Matrix({**UNEVEN, ("ANT", "CAT"): 0.9}, neutral="average"), sd=12)
    second = week.simulate(5000, seed=2, provider=provider)
    target = first.team("ANT").wins >= 2
    told = explain_change(first, second, target)
    assert dict(told.news) == {"results": 2, "schedule": 1, "rosters": 1, "provider": 1}
    assert told.residual == pytest.approx(0, abs=1e-12)
    assert sum(told.forward.values()) == pytest.approx(told.after - told.before)
    assert sum(told.backward.values()) == pytest.approx(told.after - told.before)
    assert told.forward["results"] < -0.05 and told.forward["provider"] > 0.02
    # A new date and a new roster move nothing with this provider, whenever they come.
    assert told.forward["schedule"] == told.backward["schedule"] == told.forward["rosters"] == 0
    assert told.order_dependence > 0 and "in the other order" in str(told)
    assert json.loads(json.dumps(told.to_dict()))["news"]["results"] == 2
    # A settled result that was corrected is a revision.
    fixed = league(("ANT", "CAT"), rules=rules, cutoff=D + 2.5 * DAY)
    one, two = (
        s.simulate(exact=True, provider=MATRIX)
        for s in (league(("BEE", "CAT"), rules=rules, cutoff=D + 2.5 * DAY), fixed)
    )
    told = explain_change(one, two, target)
    assert dict(told.news) == {"revisions": 1} and told.residual == pytest.approx(0, abs=1e-12)
    with pytest.raises(Unsupported, match="one seed and as many draws"):
        explain_change(first, two, target)
    with pytest.raises(ValueError, match="earlier season first"):
        explain_change(second, first, target)


def test_two_futures_that_do_not_share_their_draws_are_not_paired():
    season = league()
    one, two = (season.simulate(2000, seed=s, provider=MATRIX) for s in (1, 2))
    wins = one.team("ANT").wins
    loose = one.compare(two).mean(wins)
    assert not loose.paired and loose.draws is None
    paired = one.compare(season.simulate(2000, seed=1, provider=MATRIX)).mean(wins)
    assert paired.paired and paired.delta == 0 and paired.standard_error == 0
    exact = season.simulate(exact=True, provider=MATRIX)
    held = exact.compare(season.scenario(force={"g0": "ANT"}).simulate(exact=True, provider=MATRIX))
    assert held.mean(wins).exact and held.mean(wins).delta == pytest.approx(
        1 - UNEVEN["ANT", "BEE"]
    )
    other = league(rules=toy(season="2026")).simulate(5, provider=MATRIX)
    with pytest.raises(ValueError, match="not two futures of one season"):
        one.compare(other)


def race(names, games, left, places, group=None):
    """A league of these teams with some games settled for the first and others to come."""
    count = {t: 0 for t in names}
    listings = []
    for i, (won, lost) in enumerate(games):
        listings.append(
            Listing(
                source="m",
                id=f"d{i}",
                home=won,
                away=lost,
                starts=D - (i + 2) * DAY,
                result=Result(1),
            )
        )
        count[won] += 1
        count[lost] += 1
    for i, (a, b) in enumerate(left):
        listings.append(Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY))
    rules = Competition(
        "basketball",
        "race",
        "1",
        "1",
        tuple(Team(t, groups={"side": (group or {}).get(t, "one")}) for t in names),
        ranking=Ranking(level="side"),
    )
    return freeze(rules, listings, D)


def certain_by_hand(season, team, place):
    """Every way the games left can go, the table made each time, ties against the claim."""
    members = next(m for m in season.competition.groups("side").values() if team in m)
    now = {t: r.won for t, r in season.table().items()}
    left = [f.sides for f in season.remaining]
    worst, sure_out = {}, True
    for winners in product(*left):
        won = {t: now[t] + winners.count(t) for t in now}
        mine = won[team]
        level = sum(won[t] >= mine for t in members if t != team)
        above = sum(won[t] > mine for t in members if t != team)
        worst[mine] = max(worst.get(mine, 0), level)
        sure_out &= above >= place
    guarantee = None
    for wins in sorted(worst, reverse=True):
        if worst[wins] >= place:
            break
        guarantee = wins
    status = "clinched" if guarantee == min(worst) else "eliminated" if sure_out else "open"
    return guarantee, status


@settings(max_examples=150, deadline=None)
@given(
    seed=st.integers(0, 2**32 - 1),
    n=st.integers(3, 6),
    split=st.booleans(),
    place=st.integers(1, 4),
)
def test_certainty_is_that_of_every_way_the_games_can_go(seed, n, split, place):
    """The teams play as many games in all. Some are over, and up to nine are left."""
    rng = np.random.default_rng(seed)
    names = [f"t{i}" for i in range(n)]
    group = {t: "two" if split and i >= n - 2 and n > 4 else "one" for i, t in enumerate(names)}
    pairs = [(a, b) for i, a in enumerate(names) for b in names[:i]] * 2
    rng.shuffle(pairs)
    left = [tuple(p) for p in pairs[: int(rng.integers(1, 10))]]
    strong = rng.random(n)
    done = []
    for a, b in pairs[len(left) :]:
        i, j = names.index(a), names.index(b)
        done.append((a, b) if rng.random() < strong[i] / (strong[i] + strong[j] + 1e-9) else (b, a))
    season = race(names, done, left, place, group)
    team = names[int(rng.integers(n))]
    size = sum(group[t] == group[team] for t in names)
    if place >= size:
        return
    claim = season.certain(team, place)
    assert (claim.guarantee, claim.status) == certain_by_hand(season, team, place)
    assert claim.left == sum(team in g for g in left)


def test_certain_is_said_of_proof_and_not_of_every_draw():
    """The claims of a short race, worked out by hand in the comments."""
    left = [("a", "b"), ("a", "c"), ("b", "c")]
    done = [("a", "b"), ("a", "b"), ("a", "c"), ("b", "c"), ("c", "b"), ("a", "c")]
    season = race(["a", "b", "c"], done, left, 1)
    claim = season.certain("a", 1)
    assert (claim.status, claim.won, claim.guarantee, claim.number) == ("clinched", 4, 4, 0)
    assert season.certain("b", 1).status == "eliminated"
    # Even odds against it being seen is not proof of anything.
    season = race(["a", "b", "c"], done[:3], [*left, ("b", "c"), ("c", "b"), ("a", "c")], 1)
    long = Matrix({("a", "b"): 0.999, ("a", "c"): 0.999, ("b", "c"): 0.5, ("c", "b"): 0.5})
    future = season.simulate(200, seed=1, provider=long)
    assert future.probability(future.team("a").seed == 1) == 1
    # a is 3-0 and has c twice and b once. With four wins it has lost twice, to c, which can
    # have those and all three from b: five. With five it has lost once, and c can have four.
    claim = season.certain("a", 1)
    assert claim.status == "open" and claim.guarantee == 5 and "2 more" in str(claim)
    assert claim.to_dict()["proof"].startswith("every way")
    found = season.combinations("a", 1, ["g0", "g1"])
    assert {tuple(x["winners"].values()): x["status"] for x in found} == {
        ("a", "a"): "clinched",
        ("a", "c"): "open",
        ("b", "a"): "open",
        ("b", "c"): "open",
    }
    for wrong, why in ((0, "from 1 to 2"), (3, "from 1 to 2")):
        with pytest.raises(ValueError, match=why):
            season.certain("a", wrong)
    with pytest.raises(ValueError, match="not still to come"):
        season.combinations("a", 1, ["d0"])
    with pytest.raises(Unsupported, match="a draw counts as part"):
        league(draws=True).certain("ANT", 1)
    uneven = race(["a", "b", "c"], done, left[:1], 1)
    with pytest.raises(Unsupported, match="as many games"):
        uneven.certain("a", 1)
    with pytest.raises(Unsupported, match="owed and not listed"):
        freeze(toy(), [], D).certain("ANT", 1)


def test_the_hardest_games_left_are_so_for_anyone():
    """ANT is best and DOG worst. ANT never has to play ANT, which is no credit to its schedule."""
    strong = Strengths({"ANT": 10, "BEE": 0, "CAT": 0, "DOG": -10}, home=3, sd=12)
    season = league(("ANT", "CAT", "ANT", "BEE"))
    found = season.difficulty(strong)
    # Left are ANT at home to DOG and BEE at home to CAT.
    from statseye.engine.season.providers import phi

    assert list(found) == ["DOG", "CAT", "BEE", "ANT"]
    assert found["DOG"]["chance"] == pytest.approx((2 * phi(-13 / 12)) / 2)
    assert found["BEE"]["chance"] == pytest.approx((phi(13 / 12) + phi(-7 / 12)) / 2)
    assert found["ANT"] == {"games": 1, "home": 1, "chance": pytest.approx(phi(13 / 12))}
    assert league(DONE).difficulty(strong)["ANT"]["chance"] is None
    with pytest.raises(Unsupported, match="pass a provider"):
        season.difficulty()


def test_the_tour_runs_and_comes_out_the_same(capsys):
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path

    spec = spec_from_file_location("tour", Path(__file__).parent.parent / "examples/season_tour.py")
    tour = module_from_spec(spec)
    spec.loader.exec_module(tour)
    first = tour.main(2000)
    text = capsys.readouterr().out
    assert tour.main(2000) == first and capsys.readouterr().out == text
    assert "The table at the cutoff" in text and "champion: Beeston" in text


def test_a_game_that_begins_is_told_from_one_that_is_moved_or_put_off():
    season = synthetic.four()
    f = season.remaining[0]
    law = Law([-1, 1], [0.3, 0.7], margin=[-5, 6])

    def now(**how):
        return replace(
            season,
            fixtures=tuple(replace(x, **how) if x.id == f.id else x for x in season.fixtures),
        )

    first = season.simulate(200, seed=3, partial=True)
    begun = now(status="in_progress").simulate(200, seed=3, live={f.id: law}, partial=True)
    target = first.team(f.home).champion
    assert dict(explain_change(first, begun, target).news) == {"live": 1}
    late = f.starts + timedelta(days=1)
    for how in (dict(starts=late), dict(status="postponed", starts=None), dict(status="postponed")):
        told = explain_change(first, now(**how).simulate(200, seed=3, partial=True), target)
        assert dict(told.news) == {"schedule": 1} and abs(told.residual) < 1e-12
    both = now(status="in_progress", starts=late).simulate(200, seed=3, live={f.id: law})
    told = explain_change(first, both, target)
    assert dict(told.news) == {"schedule": 1} and abs(told.residual) < 1e-12


def test_a_bracket_takes_its_sides_from_places_there_are():
    rules = synthetic.four().competition
    with pytest.raises(ValueError, match=r"takes place 1 of four, and there is none. Groups"):
        replace(rules, key="five")
    ties = [
        replace(t, b=replace(t.b, place=5)) if t.key == "1-4" else t for t in rules.bracket.ties
    ]
    with pytest.raises(ValueError, match="1-4 takes place 5 of four"):
        replace(rules, bracket=replace(rules.bracket, ties=tuple(ties)))
