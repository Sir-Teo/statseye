"""Seasons that keep the doubt about each team and still play games by possessions."""

import json

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_engine_season_simulation import BEST_OF_SEVEN, TEAMS, league, same, semis, toy

from statseye.engine.future import Unsupported
from statseye.engine.season import places
from statseye.engine.season.__main__ import main
from statseye.engine.season.providers import Matchup
from statseye.engine.season.story import FAR, Attacks, Doubted, tell

RATING = {"ANT": 6, "BEE": 2, "CAT": -2, "DOG": -6}
PAIR = Matchup("ANT", "DOG", "regular")


def given(error=5.0, **more):
    return Doubted.rated(RATING, error=dict.fromkeys(TEAMS, error), home=2.0, **more)


def test_without_doubt_a_game_is_as_the_possessions_have_it():
    plain, none = Attacks.rated(RATING, home=2.0), given(0.0)
    for home, away in (("ANT", "DOG"), ("DOG", "ANT"), ("BEE", "CAT")):
        for neutral in (False, True):
            ask = Matchup(home, away, "regular", neutral)
            one, two = plain.law(ask), none.law(ask)
            assert two.wins() == pytest.approx(one.wins(), abs=5e-4)
            mean = [float(x.chance @ x.margin) for x in (one, two)]
            assert mean[1] == pytest.approx(mean[0], abs=0.2)
    assert none.policy(PAIR).law().apart(plain.policy(PAIR).law()) == 0


def test_the_table_is_fair_to_both_sides_and_rises():
    ends = given().ends
    edge = np.linspace(-FAR - 5, FAR + 5, 401)
    won = ends.beats(edge)
    assert (np.diff(won) >= 0).all() and np.allclose(won + won[::-1], 1, atol=1e-9)
    assert ends.beats([np.inf, -np.inf, 0]) == pytest.approx([ends.beats([FAR])[0],
                                                             ends.beats([-FAR])[0], 0.5])  # fmt: skip
    u = np.random.default_rng(1).random(len(edge))
    # The home side wins exactly when its number is high enough, and nobody draws.
    gap = ends.gaps(edge, u)
    assert np.array_equal(gap > 0, u >= 1 - won) and gap.all()


def test_a_margin_falls_where_the_law_has_it():
    ends, u = given().ends, (np.arange(200_000) + 0.5) / 200_000
    for x in (-7.0, 3.4):
        gap = ends.gaps(np.full(len(u), x), u)
        law = ends.law(np.array([x]), np.array([1.0]))
        held = np.array([(gap == m).mean() for m in law.margin])
        assert np.abs(held - law.chance).max() < 2e-5


def test_a_winner_that_is_known_keeps_the_margin_on_its_side():
    made, u = given(), np.random.default_rng(2).random(50_000)
    edge = np.full(len(u), -4.0)
    for way in (1, -1):
        gap = made.gaps(edge, u, way)
        assert (np.sign(gap) == way).all()
        free = made.gaps(edge, u)
        assert np.abs(gap.mean() - free[np.sign(free) == way].mean()) < 0.2


def test_the_seasons_have_a_game_as_often_as_its_law_says():
    season, made = league(), given(8.0)
    future = season.simulate(60_000, seed=3, provider=made)
    for f in season.remaining:
        said = made.law(Matchup(f.home, f.away, f.stage, f.neutral)).wins()
        won = (np.unpackbits(future._held["outcome"], axis=1)[:, future.plan.games.index(f)]).mean()
        assert won == pytest.approx(said, abs=0.008)
        # The doubt takes some of the edge away.
        plain = given(0.0).law(Matchup(f.home, f.away, f.stage, f.neutral)).wins()
        assert abs(said - 0.5) < abs(plain - 0.5)


def test_a_team_that_is_better_than_thought_is_so_all_season():
    season = league()
    spread = [season.simulate(20_000, seed=5, provider=given(e))._held["wins"].std(axis=0).mean()
              for e in (0.0, 5.0, 12.0)]  # fmt: skip
    assert spread[0] < spread[1] < spread[2]


def test_a_draw_is_the_same_however_it_is_reached_and_can_be_followed():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    whole = season.simulate(600, seed=9, provider=given())
    for how in (dict(batch=7), dict(batch=333, workers=4)):
        assert same(whole, season.simulate(600, seed=9, provider=given(), **how))
    champions = set()
    for draw in range(40):
        path = whole.path(draw)  # It raises if a series does not come out the same again.
        won = whole.plan.teams[int(whole._held["winner"][draw, -1])]
        assert path.champion == won
        champions.add(won)
    assert len(champions) > 1
    told = tell(whole.path(0))
    assert not told.check() and not told.coherent


def test_what_a_team_is_without_somebody():
    made = given(players={"x": 5.0})
    out = Matchup("ANT", "DOG", "regular", missing={"ANT": ("x",)})
    assert made.bonus(out) == made.bonus(PAIR) - 5
    assert made.law(out).wins() < made.law(PAIR).wins()
    with pytest.raises(Unsupported):
        made.law(Matchup("ANT", "DOG", "regular", missing={"ANT": ("y",)}))


def test_what_is_refused_and_how_it_is_named():
    with pytest.raises(ValueError, match="each rated team"):
        Doubted.rated(RATING, error={"ANT": 1.0}, home=2.0)
    for wrong in (-1.0, float("nan")):
        with pytest.raises(ValueError, match="not below zero"):
            given(wrong)
    with pytest.raises(Unsupported):
        given().law(Matchup("ANT", "ELK", "regular"))
    with pytest.raises(Unsupported, match="cannot be listed in full"):
        league().simulate(provider=given(), exact=True)
    assert given().id == given().id != given(4.0).id
    assert given().to_dict()["provider"] == "doubted"
    json.dumps(given().to_dict())


def test_it_is_told_only_where_it_is_asked_for(tmp_path, capsys):
    (place,) = places.invented(tmp_path, ["basketball"])
    assert place.provider is places.learned
    assert places.doubting([place])[0].provider is places.unsure
    season = place.read(place.start).season
    one, two = places.learned(season), places.unsure(season)
    assert {t: a.two for t, a in one.attacks.items()} == {t: a.two for t, a in two.attacks.items()}
    ask = ["app", "--sport", "basketball", "--view", "simulate",
           "--select", json.dumps({"draws": 200})]  # fmt: skip
    told = []
    for more in ([], ["--doubt"]):
        assert main([*ask, *more]) == 0
        told.append(json.loads(capsys.readouterr().out))
    assert told[0] != told[1]
    assert main(["app", "--sport", "soccer", "--view", "simulate", "--doubt"]) == 2
    assert "--doubt is for seasons" in capsys.readouterr().err
