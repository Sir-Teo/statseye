"""Seasons that keep the doubt about each team and still play games by possessions."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_engine_season_simulation import (
    BEST_OF_SEVEN,
    DAY,
    TEAMS,
    D,
    league,
    same,
    semis,
    toy,
)

from statseye.engine.future import Unsupported
from statseye.engine.season import places, story
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.ask import World, ask
from statseye.engine.season.bracket import Bracket, Entrant, Tie
from statseye.engine.season.providers import Matchup, Strengths
from statseye.engine.season.snapshot import Listing
from statseye.engine.season.story import FAR, Attacks, Doubted, tell
from statseye.engine.trajectory import Attack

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
    # A walkover is no large edge. It is sure.
    assert ends.beats([np.inf, -np.inf]).tolist() == [1, 0] and 0 < ends.beats([-FAR])[0]
    assert ends.beats([0]) == pytest.approx(0.5)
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


def test_who_withdrew_never_goes_through():
    final = Bracket(
        (Tie("final", "final", Entrant("ANT"), Entrant("DOG"), hosts="A", stage="late"),),
        ("final",),
        "final",
    )
    season = league(rules=toy(bracket=final))
    for gone, other in (("ANT", "DOG"), ("DOG", "ANT")):
        future = season.scenario(withdrawn=[gone]).simulate(200, seed=1, provider=given())
        plan = future.plan
        edge = plan.chances("late", False)[plan.at["ANT"], plan.at["DOG"]]
        assert plan.provider.beats(edge) == (gone == "DOG")
        assert future.probability(future.team(other).champion) == 1
        assert future.path(0).champion == other


def test_a_like_without_room_for_two_sides_far_apart_is_refused_when_it_is_given():
    for like in (Attack(0.5, 0.2, 0.13), Attack(0.15, 0.35, 0.13)):
        Attacks.rated(RATING, home=2.0, like=like)
        with pytest.raises(ValueError, match="like leaves no room for sides 60 points apart"):
            given(like=like)
    close = given(like=Attack(0.4, 0.11, 0.13))
    assert close.law(PAIR).wins() > 0.5


def test_several_workers_make_one_table(monkeypatch):
    made = []

    def slow(*args):
        time.sleep(0.05)
        made.append(args)
        return object()

    monkeypatch.setattr(story, "_TABLES", {})
    monkeypatch.setattr(story, "_Ends", slow)
    every = [given() for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        held = list(pool.map(lambda one: one.ends, every))
    assert len(made) == 1 and all(x is held[0] for x in held)


def test_a_game_a_series_may_not_need_is_not_won_as_often_as_its_law_says():
    """That a series goes so far is news of its two sides. ``docs/seasons.md`` tells it so."""
    done, hosts = ["ANT", "CAT", "ANT", "BEE", "ANT", "BEE"], BEST_OF_SEVEN
    rules = toy(bracket=semis(hosts=hosts))
    # The better side is first and meets the last. All seven of their games are listed.
    games = [Listing(source="made", id=f"k{n}", home="ANT" if h == "A" else "DOG",
                     away="DOG" if h == "A" else "ANT", basis="synthetic",
                     starts=D + (10 + 2 * n) * DAY, stage="late")
             for n, h in enumerate(hosts, 1)]  # fmt: skip
    season = league(done, rules=rules, cutoff=D + 7 * DAY, extra=games)
    for error in (0.0, 4.0):
        future = season.simulate(60_000, seed=3, provider=given(error))
        for x in games:
            played = future.plays_fixture(x.id)
            won = future.given(played).estimate(future.wins_fixture(x.id, "ANT"))
            law = future.plan.ends(x.id)
            said = law.wins() if x.home == "ANT" else 1 - law.wins()
            needed = future.estimate(played).probability == 1
            assert needed == (x.id in ("k1", "k2", "k3", "k4"))
            if needed or not error:
                assert abs(won.probability - said) < 4 * won.standard_error
            else:
                assert won.probability < said - 6 * won.standard_error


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


def test_who_wins_one_game_is_told_by_its_law_and_not_counted():
    season, made = league(), given(8.0)
    world = World(future=season.simulate(2_000, seed=3, provider=made))
    for f in season.remaining:
        said = made.law(Matchup(f.home, f.away, f.stage, f.neutral)).wins()
        (row,) = ask(world, f"chance of beats({f.home}, {f.id})").rows
        assert (row["how"], row["error"], row["value"]) == ("direct", 0.0, said)
        assert abs(row["sampled"]["value"] - said) < 5 * row["sampled"]["error"]
        why = row["support"]["why"]
        assert "over all the strengths" in why and "in every season" not in why
    # Given another result it is news of who is strong, so it is counted, as everywhere.
    one, two = season.remaining[:2]
    (row,) = ask(world, f"chance of beats({one.home}, {one.id}) given "
                        f"beats({two.home}, {two.id})").rows  # fmt: skip
    assert row["how"] == "sampled"
    # A provider that gives no law over all the strengths has it counted too.
    drawn = Strengths(RATING, home=2.0, sd=12.0, error=dict.fromkeys(TEAMS, 5.0))
    world = World(future=season.simulate(2_000, seed=3, provider=drawn))
    (row,) = ask(world, f"chance of beats({one.home}, {one.id})").rows
    assert row["how"] == "sampled" and row["error"] > 0


def test_it_says_that_a_game_under_way_leaves_the_doubt_out(tmp_path):
    made = given()
    (said,) = [x for x in made.assumptions if "under way" in x]
    assert "doubt about them left out" in said and "jump" in said
    # Its first moment is played as rated, and not as it was told before it.
    opened = made.policy(PAIR).law().wins()
    assert opened == pytest.approx(given(0.0).law(PAIR).wins(), abs=5e-4)
    assert opened - made.law(PAIR).wins() > 0.005
    app = Application(places.doubting(places.invented(tmp_path, ["basketball"])))
    told = app.answer("simulate", app.select({"draws": 200}))["data"]
    assert said in told["assumptions"]


def test_a_watch_is_not_opened_with_another_forecast_than_its_own(tmp_path, capsys):
    """What a watch published is asked again as it was."""
    for asked in ("--doubt", "--exact"):
        assert main(["app", "--watch", str(tmp_path), "--view", "today", asked]) == 2
        assert "--doubt and --exact do not go with --watch" in capsys.readouterr().err


def test_a_season_of_the_nba_has_it_and_the_one_before_is_asked_for_by_name(tmp_path, monkeypatch):
    """By the owner's decision of December 24, 2026. See ``research/decisions.md``."""
    from statseye.engine.season import chronicle, night, recorded

    (four,) = places.invented(tmp_path / "four", ["basketball"])
    made = SimpleNamespace(records=four.records, title="", note="", start=four.start, end=four.end,
                           games=dict, planned=(), lacks={}, names={}, actors={})  # fmt: skip
    monkeypatch.setattr(places, "_players", lambda *_: {"names": {}})
    monkeypatch.setattr(places, "_again", lambda *_: None)
    monkeypatch.setattr(chronicle, "archived", lambda *_, **__: made)
    monkeypatch.setattr(night, "archived", lambda *_, **__: made)
    (tmp_path / "20260412.gz").touch()
    year = places.archived(tmp_path / "a", 2026, data=tmp_path, plays=[])
    evening = places.evening(tmp_path / "b", "2026-04-12", data=tmp_path, plays=[tmp_path])
    held = {}
    monkeypatch.setattr(recorded, "pinned", lambda into: {
        "archive": {"scope": json.dumps({"season": "2027"})}})  # fmt: skip
    monkeypatch.setattr("statseye.engine.season.nba.archive", lambda *_: None)
    monkeypatch.setattr(recorded, "open", lambda into, archive, **told: held.update(told))
    recorded.nba(tmp_path)
    for provider in (year.provider, evening.provider, held["provider"]):
        assert provider is places.unsure
    recorded.nba(tmp_path, forecast=None)
    assert held["provider"] is places.learned
    assert places.option(year) == Doubted.name == "doubted"
    (exact,) = places.exactly([year])
    assert exact.provider is places.learned and places.option(exact) is None
    # Asked for twice it is the same, and it goes back and forth.
    assert places.doubting([year])[0].provider is places.unsure
    assert places.doubting([exact])[0].provider is places.unsure
    for provider in (places.learned, places.unsure):
        assert places.named(places.option(replace(year, provider=provider))) is provider
    with pytest.raises(ValueError, match="no forecast here is called 'other'"):
        places.named("other")
    with pytest.raises(ValueError, match="--exact is for seasons"):
        places.exactly(places.invented(tmp_path / "soccer", ["soccer"]))


def test_a_live_folder_goes_on_with_the_forecast_it_was_begun_with(tmp_path, monkeypatch):
    from statseye.engine.season import live, nba

    held = {}
    monkeypatch.setattr(nba, "archive", lambda *_: None)
    monkeypatch.setattr(live, "make", lambda *_, **told: held.update(told))

    def begun(folder, **more):
        live.prepare(folder, tmp_path, data=tmp_path, year=2027, **more)
        return held["provider"], held["forecast"]

    new, old = tmp_path / "new", tmp_path / "old"
    assert begun(new) == (places.unsure, "doubted")
    assert begun(new, exact=True) == (places.learned, None)
    for folder, pin in ((new, {"forecast": "doubted"}), (old, {})):
        folder.mkdir()
        (folder / "archive.json").write_text(json.dumps(pin))
    assert begun(new) == (places.unsure, "doubted")
    # Every folder begun before there was a choice says nothing of it.
    assert begun(old) == begun(old, exact=True) == (places.learned, None)
    with pytest.raises(ValueError, match="was begun with the doubt about each team kept"):
        begun(new, exact=True)
    assert begun(new, provider=given)[0] is given


def test_an_invented_league_has_it_only_where_it_is_asked_for(tmp_path, capsys):
    (place,) = places.invented(tmp_path, ["basketball"])
    assert place.provider is places.learned
    assert places.doubting([place])[0].provider is places.unsure
    season = place.read(place.start).season
    one, two = places.learned(season), places.unsure(season)
    assert {t: a.two for t, a in one.attacks.items()} == {t: a.two for t, a in two.attacks.items()}
    asked = ["app", "--sport", "basketball", "--view", "simulate",
             "--select", json.dumps({"draws": 200})]  # fmt: skip
    told = []
    for more in ([], ["--doubt"], ["--exact"]):
        assert main([*asked, *more]) == 0
        told.append(json.loads(capsys.readouterr().out))
    assert told[0] != told[1] and told[0] == told[2]
    assert main([*asked, "--doubt", "--exact"]) == 2
    assert "give one of --doubt and --exact" in capsys.readouterr().err
    assert main(["app", "--sport", "soccer", "--view", "simulate", "--doubt"]) == 2
    assert "--doubt is for seasons" in capsys.readouterr().err
