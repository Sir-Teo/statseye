"""What it would take: results of the games left that, put in together, bring a chance up to a level.

Each answer is checked against the seasons played again with those results put in, as anyone
would ask for them, and the search against the rule it states."""

import json
from math import log, sqrt

import numpy as np
import pytest
from test_engine_season_horizons import _page

from statseye.engine.future import Unsupported
from statseye.engine.season import Matrix, synthetic, views
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.horizons import future
from statseye.engine.season.places import invented, league
from statseye.engine.season.server import respond
from statseye.engine.season.takes import FLOOR, RULE, Z, takes

DRAWS = 4_000
CUTOFF = "2026-11-08T12:00:00Z"
"""Six games of the table left, and the bracket after them."""
EARLIER = "2026-11-05T12:00:00Z"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return Application([league(tmp_path_factory.mktemp("takes") / "four.sqlite")])


@pytest.fixture(scope="module")
def seasons(app):
    return future(app, cutoff=CUTOFF, draws=DRAWS).future


def first(future, team):
    return future.team(team).seed == 1


def put_in(app, steps, cutoff=CUTOFF):
    """The seasons with the results put in, asked for as anyone would ask for them."""
    force = {s["game"]: {"winner": s["result"]} for s in steps}
    return future(app, cutoff=cutoff, draws=DRAWS, scenario={"force": force}).future


def test_what_it_takes_is_said_from_the_seasons_the_search_did_not_look_at(app, seasons):
    target = first(seasons, "alder-bay")
    told = takes(seasons, target, 0.9)
    assert told["reached"] and told["why"] is None and told["kind"] == "intervention"
    assert "note" not in told
    assert [(s["game"], s["result"]) for s in told["steps"]] == [
        ("game-10-1", "alder-bay"), ("game-11-1", "alder-bay")]  # fmt: skip
    after = put_in(app, told["steps"])
    odd = (np.arange(DRAWS) % 2 == 1) & ~seasons._unknown(target.needs)
    odd &= ~after._unknown(target.needs)
    a, b = target.holds(after.columns)[odd], target.holds(seasons.columns)[odd]
    assert told["seasons"] == odd.sum()
    assert told["after"]["chance"] == pytest.approx(a.mean())
    assert told["before"]["chance"] == pytest.approx(b.mean())
    assert told["moved"]["by"] == pytest.approx(a.mean() - b.mean())
    gaps = a.astype(float) - b
    assert told["moved"]["error"] == pytest.approx(gaps.std() / sqrt(odd.sum()))
    p = told["after"]["chance"]
    assert told["after"]["error"] == pytest.approx(sqrt(p * (1 - p) / odd.sum()))
    assert told["now"]["chance"] == seasons.probability(target)
    # How often all of them come about, among all the seasons.
    every = np.ones(DRAWS, bool)
    for s in told["steps"]:
        k = [g.id for g in seasons.plan.games].index(s["game"])
        every &= seasons._outcome(k) == (1 if s["result"] == s["home"] else -1)
    assert told["combination"]["chance"] == pytest.approx(every.mean())


def test_each_step_is_the_one_its_rule_chooses(seasons):
    """Every way of every game left, weighed in the even-numbered seasons, as the rule says."""
    target = first(seasons, "dunmere")
    told = takes(seasons, target, 0.6)
    hit = target.holds(seasons.columns)
    kept = (np.arange(DRAWS) % 2 == 0) & ~seasons._unknown(target.needs)
    games = [g.id for g in seasons.plan.games]
    assert told["steps"]
    for step in told["steps"]:
        at = hit[kept].mean()
        best = None
        for k, game in enumerate(seasons.plan.games):
            if any(s["game"] == game.id for s in told["steps"][: told["steps"].index(step)]):
                continue
            out = seasons._outcome(k)
            for way in (1, -1):
                here, rest = kept & (out == way), kept & (out != way)
                if here.sum() < FLOOR or rest.sum() == 0:
                    continue
                then, other, p = hit[here].mean(), hit[rest].mean(), here.sum() / kept.sum()
                error = (1 - p) * sqrt(then * (1 - then) / here.sum()
                                       + other * (1 - other) / rest.sum())  # fmt: skip
                if then - at <= Z * error:
                    continue
                score = ((then - at) / -log(p), -k, way)
                if best is None or score > best[0]:
                    best = (score, game.id, way, p, then, here)
        _, game, way, p, then, here = best
        k = games.index(game)
        assert (step["game"], step["result"]) == (game, seasons.plan.games[k].home if way == 1
                                                  else seasons.plan.games[k].away)  # fmt: skip
        assert step["chance"] == pytest.approx(p) and step["then"] == pytest.approx(then)
        kept = here
    assert told["reached"] == (told["after"]["chance"] >= 0.6)


def test_already_there_asks_for_nothing(seasons):
    told = takes(seasons, first(seasons, "alder-bay"), 0.3)
    assert told["reached"] and told["steps"] == [] and told["after"] is None
    assert told["why"] == "it is there already, so nothing need be put in"


def test_what_raises_it_no_further_falls_short_and_says_why(seasons):
    """A title is decided in the bracket, where seeds change little: one result is all that is
    found, and once it is put in, the seasons the search did not look at hardly move."""
    told = takes(seasons, seasons.team("dunmere").champion, 0.6)
    assert [(s["game"], s["result"]) for s in told["steps"]] == [("game-10-2", "corran")]
    assert not told["reached"]
    assert told["why"] == "no further way a game left can go raises it by more than chance alone"
    assert abs(told["moved"]["by"]) < 3 * told["moved"]["error"] + 0.01


def test_nothing_that_raises_it_says_so(seasons):
    told = takes(seasons, first(seasons, "corran"), 0.5, games=["game-12-1"])
    assert not told["reached"] and told["steps"] == [] and told["after"] is None
    assert told["why"] == "no way a game left can go raises it by more than chance alone"


def test_a_level_every_season_is_below_is_looked_for_even_where_the_half_searched_is_not(
    seasons,
):
    """Brinmouth's first place: 21.7% in every season, 22.6% in the half searched. At 22% one
    way is still looked for, and said from the other half, as at 30%."""
    target = first(seasons, "brinmouth")
    told, higher = takes(seasons, target, 0.22), takes(seasons, target, 0.30)
    assert told["now"]["chance"] < 0.22 and told["steps"] and told["reached"]
    assert [(s["game"], s["result"]) for s in told["steps"]] == [("game-11-2", "brinmouth")]
    assert told["steps"] == higher["steps"] and told["after"] == higher["after"]


def test_where_the_halves_differ_and_nothing_is_found_it_says_so(seasons):
    told = takes(seasons, first(seasons, "brinmouth"), 0.22, games=["game-12-2"])
    assert told["steps"] == [] and not told["reached"]
    assert told["why"] == (
        "no way a game left can go raises it by more than chance alone: in the half of the "
        "seasons searched it is at 22.6% already, while in all of them it is at 21.7%, below "
        "the level, and the two differ by chance"
    )


def test_ways_found_in_too_few_seasons_are_told_apart_from_none(seasons):
    told = takes(seasons, first(seasons, "brinmouth"), 0.5, floor=10**6)
    assert told["steps"] == []
    assert told["why"] == (
        "no way a game left can go raises it by more than chance alone; 6 ways raise it, but each "
        "came about in fewer than 1000000 of the seasons searched, too few to tell from chance"
    )


def test_it_puts_together_no_more_than_it_may(seasons):
    told = takes(seasons, first(seasons, "dunmere"), 0.99, most=1)
    assert len(told["steps"]) == 1 and not told["reached"]
    assert told["why"] == "1 results are put together at most, and these fall short"


def test_a_way_found_in_too_few_seasons_is_not_taken(seasons):
    """Alder Bay's win in game-10-1 comes about in 40% of the 2,000 seasons searched: not enough
    where 900 are asked for."""
    told = takes(seasons, first(seasons, "alder-bay"), 0.9, floor=900)
    assert [(s["game"], s["result"]) for s in told["steps"]] == [("game-11-1", "alder-bay")]
    assert takes(seasons, first(seasons, "alder-bay"), 0.9, floor=1500)["steps"] == []


def test_a_result_already_put_in_is_not_one_to_find(app):
    put = {"force": {"game-10-1": {"winner": "dunmere"}}}
    f = future(app, cutoff=CUTOFF, draws=DRAWS, scenario=put).future
    with pytest.raises(Unsupported, match="game-10-1 is not a game of the table still to come"):
        takes(f, first(f, "alder-bay"), 0.9, games=["game-10-1", "game-11-1"])
    assert "game-10-1" not in {s["game"] for s in takes(f, first(f, "alder-bay"), 0.9)["steps"]}


def test_only_the_games_named_are_looked_at(seasons):
    told = takes(seasons, first(seasons, "alder-bay"), 0.9, games=["game-11-1", "game-12-1"])
    assert {s["game"] for s in told["steps"]} <= {"game-11-1", "game-12-1"}
    with pytest.raises(Unsupported, match="game-01-1 is not a game of the table still to come"):
        takes(seasons, first(seasons, "alder-bay"), 0.9, games=["game-01-1"])


def test_what_it_refuses(seasons):
    target = first(seasons, "alder-bay")
    for level in (0, -0.1, 1.5):
        with pytest.raises(ValueError, match="a level is a chance above 0 and at most 1"):
            takes(seasons, target, level)
    with pytest.raises(Unsupported, match="before any condition"):
        takes(seasons.given(seasons.team("corran").champion), target, 0.9)


def test_strengths_drawn_for_each_season_are_said(tmp_path):
    own = Application([league(tmp_path / "four.sqlite")])
    f = future(own, cutoff=CUTOFF, draws=DRAWS).future
    f.plan.__dict__["drawn"] = True
    told = takes(f, first(f, "alder-bay"), 0.9)
    assert "news of how strong a side is" in told["note"]


def test_every_way_counted_has_no_sampling_error():
    season = synthetic.four()
    exact = season.simulate(exact=True, provider=Matrix({}, default=0.5, neutral="average"))
    team = exact.competition.ids[0]
    target = exact.team(team).seed == 1
    told = takes(exact, target, 0.9)
    assert told["steps"] and told["after"]["error"] == 0 and told["moved"]["error"] == 0
    assert told["combination"]["error"] == 0
    # Every way is counted, so all of them are searched, and the chances are exact.
    assert told["seasons"] == int(((exact._share > 0) & ~exact._unknown(target.needs)).sum())
    force = {s["game"]: None if s["result"] is None else s["result"] for s in told["steps"]}
    after = exact.season.scenario(force=force).simulate(
        exact=True, provider=Matrix({}, default=0.5, neutral="average"))  # fmt: skip
    assert told["after"]["chance"] == pytest.approx(after.probability(target), abs=1e-12)
    assert told["moved"]["by"] == pytest.approx(told["after"]["chance"] - told["now"]["chance"])
    # Nothing is sampled, so no way needs to be found in enough seasons to be weighed.
    assert takes(exact, target, 0.9, floor=10**6)["steps"] == told["steps"]


def test_a_tie_goes_to_the_earlier_game():
    """Every game an even chance, and either of two wins will do: the earlier game is chosen."""
    exact = synthetic.four().simulate(exact=True, provider=Matrix({}, default=0.5,
                                                                  neutral="average"))  # fmt: skip
    one, two = exact.plan.games[0], exact.plan.games[1]
    either = exact.wins_fixture(one.id, one.home) | exact.wins_fixture(two.id, two.away)
    told = takes(exact, either, 0.9)
    assert [(s["game"], s["result"]) for s in told["steps"]] == [(one.id, one.home)]
    told = takes(exact, either, 0.9, games=[two.id, one.id])
    assert [(s["game"], s["result"]) for s in told["steps"]] == [(one.id, one.home)]


# Back to where it was.


def test_back_to_where_it_was_is_the_chance_then_asked_the_same_way(app):
    f = future(app, cutoff=CUTOFF, draws=DRAWS)
    told = f.takes("seed(dunmere) = 1", back=3)
    then = future(app, cutoff=EARLIER, draws=DRAWS)
    assert told["since"]["cutoff"] == "2026-11-05T12:00:00.000000Z"
    assert told["since"]["selection"] == then.id
    assert told["level"] == told["since"]["chance"] == then.probability(first(then.future,
                                                                              "dunmere"))  # fmt: skip
    assert told["question"] == "seed(dunmere) = 1" and told["selection"] == f.id
    assert told["now"]["chance"] < told["level"] <= told["after"]["chance"]


def test_what_the_forecast_refuses(app):
    f = future(app, cutoff=CUTOFF, draws=DRAWS)
    with pytest.raises(ValueError, match="give a level or how many days back"):
        f.takes("champion(corran)")
    with pytest.raises(ValueError, match="give a level or how many days back"):
        f.takes("champion(corran)", level=0.5, back=1)
    with pytest.raises(ValueError, match="back is a whole number of days, 1 or more"):
        f.takes("champion(corran)", back=0)
    with pytest.raises(Unsupported, match="its chance was 0 then"):
        f.takes("seed(corran) = 1 and seed(dunmere) = 1", back=1)


def test_the_same_through_python_the_api_the_command_and_another_app(app, tmp_path, capsys):
    asked = {"cutoff": CUTOFF, "draws": DRAWS}
    s = app.select(asked)
    told = views.takes(app, s, "seed(alder-bay) = 1", level="90%")
    assert told == future(app, s).takes("seed(alder-bay) = 1", level=0.9)
    assert views.takes(app, s, "seed(alder-bay) = 1", level="0.9") == told
    status, _, body = respond(app, "/api/takes", {"s": json.dumps(asked),
                                                  "question": "seed(alder-bay) = 1",
                                                  "level": "90%"})  # fmt: skip
    assert status == 200 and json.loads(body)["data"] == json.loads(json.dumps(told))
    status, _, body = respond(app, "/api/takes", {"s": json.dumps(asked),
                                                  "question": "seed(alder-bay) = 1",
                                                  "level": "most"})  # fmt: skip
    assert status == 422 and "is no chance" in json.loads(body)["refused"]
    other = Application([league(tmp_path / "again.sqlite")])
    assert views.takes(other, other.select(asked), "seed(alder-bay) = 1", level="90%") == told
    args = ["app", "--sport", "basketball", "--view", "takes", "--select", json.dumps(asked),
            "--with", "question=seed(alder-bay) = 1", "--with", "level=90%"]  # fmt: skip
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["data"] == json.loads(json.dumps(told))


def test_soccer_counts_a_draw_as_a_way(tmp_path):
    app = Application(invented(tmp_path, ("soccer",)))
    f = future(app, app.select({"sport": "soccer", "draws": DRAWS})).future
    told = takes(f, f.team("brinmouth").seed <= 4, 0.95)
    assert told["reached"] and told["moved"]["by"] > 0.15
    # Only a draw raises the chance that a game ends level.
    game = f.plan.games[0]
    level = ~f.wins_fixture(game.id, game.home) & ~f.wins_fixture(game.id, game.away)
    told = takes(f, level, 0.9, games=[game.id])
    assert [(s["game"], s["result"]) for s in told["steps"]] == [(game.id, None)]
    assert told["steps"][0]["then"] == pytest.approx(1) and told["reached"]
    assert told["after"]["chance"] == pytest.approx(1)


# The page.


def _shown(told, folder):
    body = (f"const w={json.dumps(told)};globalThis.code=x=>x;globalThis.full_=x=>x;"
            "globalThis.md=x=>x;globalThis.moved=d=>String(d);"
            "here.tk='seed(alder-bay) = 1';return JSON.stringify(taking(w,['alder-bay']));")  # fmt: skip
    return json.dumps(_page(body, {}, folder, more=[("function taking(", "// Ahead:")]))


def test_the_page_says_what_was_found_and_how(app, tmp_path):
    told = json.loads(json.dumps(future(app, cutoff=CUTOFF, draws=DRAWS).takes(
        "seed(alder-bay) = 1", level=0.9)))  # fmt: skip
    text = _shown(told, tmp_path)
    assert "What it would take" in text and "game-10-1" in text and "alder-bay win" in text
    assert f"in the same {told['seasons']:,} seasons, which the search did not look at" in text
    assert "That reaches the level." in text and RULE in text
    short = told | {"reached": False, "why": "it falls short for a reason"}
    assert "That falls short: it falls short for a reason." in _shown(short, tmp_path)
    assert "nothing here." in _shown({"refused": "nothing here"}, tmp_path)
    there = told | {
        "steps": [],
        "after": None,
        "why": "it is there already, so nothing need be put in",
    }
    assert "it is there already, so nothing need be put in." in _shown(there, tmp_path)
    back = told | {"since": {"cutoff": "2026-11-05T12:00:00.000000Z", "chance": 0.4}}
    assert " was 40% at 2026-11-05T12:00:00.000000Z, and is " in _shown(back, tmp_path)


def test_the_seasons_the_search_did_not_look_at_can_say_no(seasons):
    """In the seasons searched, Corran's win in game-12-2 brings its title past 18%. Put in, the
    other seasons say it does no such thing: that was the search's luck."""
    told = takes(seasons, seasons.team("corran").champion, 0.18)
    assert [(s["game"], s["result"]) for s in told["steps"]] == [("game-12-2", "corran")]
    assert told["steps"][-1]["then"] >= 0.18 > told["after"]["chance"] and not told["reached"]
    assert told["why"] == ("the seasons in which these came about reach it, but put in and played "
                           "again, the seasons the search did not look at do not")  # fmt: skip


def test_the_words_say_only_what_happens(app):
    from statseye.engine.season.ask import Mistake

    f = future(app, cutoff=CUTOFF, draws=DRAWS)
    for words in ("champion(corran) given beats(corran, game-10-2)",
                  "champion(corran) if game-10-2 = corran", "champion(team) for each team"):  # fmt: skip
        with pytest.raises(Mistake, match="say only what happens"):
            f.takes(words, level=0.5)
    with pytest.raises(Mistake, match="needs something that happens or not, and this is a number"):
        f.takes("wins(corran)", level=0.5)
    with pytest.raises(Mistake) as caught:
        f.takes("champion(corrann)", level=0.5)
    assert caught.value.at == "champion(corrann)".index("corrann")
    assert caught.value.text == "champion(corrann)"
