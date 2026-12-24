"""Whether a selection's answers hold together as one simulated world, and where they are apart."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from test_engine_season_horizons import _page

from statseye.engine.season import views
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.horizons import future
from statseye.engine.season.places import doubting, invented, league
from statseye.engine.season.providers import Law, Strengths
from statseye.engine.season.server import respond
from statseye.engine.season.together import APART, FAILS, HOLDS, NOT_ASKED

DRAWS = 400
CUTOFFS = ["2026-10-24T12:00:00Z", "2026-11-03T18:00:00Z", "2026-11-08T12:00:00Z",
           "2026-11-12T12:00:00Z", "2026-11-17T12:00:00Z"]  # fmt: skip
"""From the first week of the invented league to its semifinals."""
NIGHT = "2026-11-18T00:35:00Z"
"""Each semifinal's second game is under way."""
MIDDLE = "2026-11-08T12:00:00Z"
KEYS = ["wins", "places", "bracket", "games", "next", "players"]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return Application([league(tmp_path_factory.mktemp("together") / "four.sqlite")])


@pytest.fixture
def fresh(tmp_path):
    """An application of its own, whose seasons a test may break without breaking others'."""
    return Application([league(tmp_path / "four.sqlite")])


def checks(told) -> dict:
    return {c["key"]: c for c in told["checks"]}


@pytest.mark.parametrize("cutoff", [*CUTOFFS, NIGHT])
def test_every_part_of_the_world_holds_together(app, cutoff):
    f = future(app, cutoff=cutoff, draws=DRAWS)
    told = f.together()
    assert told["status"] == "supported" and told["holds"] and told["simulation"] == f.future.id
    found = checks(told)
    assert list(found) == KEYS
    for key in ("wins", "places", "bracket"):
        assert found[key]["status"] == HOLDS and found[key]["wrong"] == 0
    assert found["players"]["status"] == NOT_ASKED
    left = [x for x in f.future.plan.games if x.id not in f.future.plan.forced]
    assert found["games"]["status"] == (HOLDS if left else NOT_ASKED)
    assert found["next"]["status"] == (HOLDS if cutoff == NIGHT else NOT_ASKED)


def test_what_may_come_next_adds_up_to_the_chance_the_seasons_play_by(app):
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    found = checks(f.together())["next"]
    assert [g["game"] for g in found["games"]] == ["1-4-game-2", "2-3-game-2"]
    for g in found["games"]:
        assert g["next"] == pytest.approx(g["now"], abs=1e-12)
        assert g["seasons"] == pytest.approx(g["now"], abs=1e-12)
        assert g["now"] == f.next(g["game"])["wins"]


def test_a_team_given_a_win_it_did_not_have_is_found(fresh):
    f = future(fresh, cutoff=MIDDLE, draws=DRAWS)
    f.future._held["wins"][7, 2] += 1
    found = checks(f.together())
    assert found["wins"]["status"] == FAILS and found["wins"]["wrong"] == 1
    assert f.together()["holds"] is False


def test_two_teams_in_one_place_are_found(fresh):
    f = future(fresh, cutoff=MIDDLE, draws=DRAWS)
    held = f.future._held
    row = int(np.flatnonzero(~held["tied"].any(1))[0])
    held["seed"][row, 0] = held["seed"][row, 1]
    assert checks(f.together())["places"]["wrong"] == 1


def test_a_tie_played_by_somebody_the_table_did_not_send_is_found(fresh):
    f = future(fresh, cutoff=MIDDLE, draws=DRAWS)
    held = f.future._held
    row = int(np.flatnonzero(~held["open"])[0])
    # The first semifinal's first side is the first place; put the second place there instead.
    held["a"][row, 0] = held["b"][row, 1]
    found = checks(f.together())["bracket"]
    assert found["status"] == FAILS and found["wrong"] == 1


def test_a_tie_won_by_somebody_not_in_it_is_found(fresh):
    f = future(fresh, cutoff=MIDDLE, draws=DRAWS)
    held = f.future._held
    row = int(np.flatnonzero(~held["open"])[0])
    sides = {int(held["a"][row, 0]), int(held["b"][row, 0])}
    held["winner"][row, 0] = next(i for i in range(4) if i not in sides)
    assert checks(f.together())["bracket"]["status"] == FAILS


def test_a_game_won_more_often_than_its_chance_says_is_found(fresh):
    f = future(fresh, cutoff=MIDDLE, draws=DRAWS)
    plan = f.future.plan
    first = plan.games[0].id
    real = plan.ends

    def ends(id):
        law = real(id)
        if id != first:
            return law
        # Say the home side wins it one time in a hundred, whatever the seasons did.
        return Law(winner=np.array([-1, 1]), chance=np.array([0.99, 0.01]))

    object.__setattr__(plan, "ends", ends)  # A plan is frozen: this one is broken on purpose.
    found = checks(f.together())["games"]
    assert found["status"] == FAILS and found["worst"]["game"] == first
    assert abs(found["worst"]["gap"]) > found["line"]


def test_a_live_chance_the_seasons_do_not_play_by_is_found(fresh):
    f = future(fresh, cutoff=NIGHT, draws=DRAWS)
    live = f.future.plan.live
    law = live["1-4-game-2"]
    live["1-4-game-2"] = Law(winner=law.winner, chance=law.chance[::-1].copy())
    assert checks(f.together())["next"]["status"] == FAILS


@pytest.mark.parametrize("pace", [None, 1.0])
def test_strengths_drawn_for_each_season_are_apart_on_purpose(tmp_path, pace):
    """Nothing gives the law of a game over all the strengths there may be, moving or not."""
    place = replace(league(tmp_path / "four.sqlite"), provider=lambda season: Strengths.learned(
        season, scale=13.0, home=2.0, pace=pace))  # fmt: skip
    f = future(Application([place]), cutoff=MIDDLE, draws=DRAWS)
    told = f.together()
    found = checks(told)["games"]
    assert found["status"] == APART and "draws its own strengths" in found["why"]
    assert told["holds"] and checks(told)["wins"]["status"] == HOLDS


def test_games_are_judged_where_the_law_is_over_all_the_strengths_drawn(tmp_path):
    """With the doubt about each team kept, a game's chance is how often the seasons have it."""
    (place,) = doubting([league(tmp_path / "four.sqlite")])
    f = future(Application([place]), cutoff=MIDDLE, draws=4_000)
    assert f.future.plan.drawn
    found = checks(f.together())["games"]
    assert found["status"] == HOLDS and found["why"] is None
    assert abs(found["worst"]["gap"]) <= found["line"]
    # A chance that is not how often they have it is found.
    plan = f.future.plan
    first = plan.games[0].id
    wrong = Law(winner=np.array([-1, 1]), chance=np.array([0.99, 0.01]))
    plan._ends[first] = wrong
    found = checks(f.together())["games"]
    assert found["status"] == FAILS and found["worst"]["game"] == first


def test_players_are_apart_where_they_are_given(tmp_path):
    place = league(tmp_path / "four.sqlite")
    app = Application([place], frozen={place.key: object()})
    found = checks(future(app, cutoff=MIDDLE, draws=DRAWS).together())["players"]
    assert found["status"] == APART and "never in them" in found["why"]


def test_soccer_and_tennis_hold_what_they_have(tmp_path):
    app = Application(invented(tmp_path, ("soccer", "tennis")))
    soccer = checks(future(app, app.select({"sport": "soccer", "draws": 200})).together())
    assert {k: c["status"] for k, c in soccer.items()} == {
        "wins": HOLDS, "places": HOLDS, "bracket": NOT_ASKED, "games": HOLDS,
        "next": NOT_ASKED, "players": NOT_ASKED}  # fmt: skip
    tennis = checks(future(app, app.select({"sport": "tennis", "draws": 200})).together())
    assert {k: c["status"] for k, c in tennis.items()} == {
        "wins": NOT_ASKED, "places": NOT_ASKED, "bracket": HOLDS, "games": NOT_ASKED,
        "next": NOT_ASKED, "players": NOT_ASKED}  # fmt: skip
    assert tennis["wins"]["why"] == "it has no table"


def test_nothing_simulated_says_why(app):
    put = {"force": {"1-4-game-1": {"winner": "corran"}}}
    told = future(app, cutoff=CUTOFFS[-1], draws=DRAWS, scenario=put).together()
    assert told["status"] == "unavailable" and told["why"].startswith("no season was simulated")


def test_the_same_through_python_the_api_the_command_and_another_app(app, tmp_path, capsys):
    asked = {"cutoff": NIGHT, "draws": DRAWS}
    s = app.select(asked)
    told = views.together(app, s)
    assert told == {"selection": s.id, **future(app, s).together()}
    status, _, body = respond(app, "/api/together", {"s": json.dumps(asked)})
    assert status == 200 and json.loads(body)["data"] == json.loads(json.dumps(told))
    other = Application([league(tmp_path / "again.sqlite")])
    assert views.together(other, other.select(asked)) == told
    args = ["app", "--sport", "basketball", "--view", "together", "--select", json.dumps(asked)]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["data"] == json.loads(json.dumps(told))


def test_the_page_says_each_check_and_what_it_looked_at(app, tmp_path):
    told = json.loads(json.dumps(future(app, cutoff=NIGHT, draws=DRAWS).together()))
    shown = _page(
        f"const k={json.dumps(told)};"
        "const out=held(k);return JSON.stringify({all:SECTIONS,text:JSON.stringify(out)});",
        {}, tmp_path,
    )  # fmt: skip
    assert shown["all"] == ["Held together"]
    text = shown["text"]
    for c in told["checks"]:
        assert c["what"] in text
    assert text.count('"Holds"') == 4 and text.count('"Not asked"') == 2
    assert "2 of 2 games under way." in text and "No frozen per-game player forecasts" not in text
    # Where something does not hold, the page says so above the checks.
    broken = told | {"holds": False}
    broken["checks"] = [c | {"status": FAILS} if c["key"] == "wins" else c for c in told["checks"]]
    shown = _page(
        f"const k={json.dumps(broken)};"
        "const out=held(k);return JSON.stringify({all:SECTIONS,text:JSON.stringify(out)});",
        {}, tmp_path,
    )  # fmt: skip
    assert "Does not hold" in shown["text"] and "not one world" in shown["text"]


def test_a_draw_counted_where_there_was_none_is_found(tmp_path):
    app = Application(invented(tmp_path, ("soccer",)))
    f = future(app, app.select({"sport": "soccer", "draws": 200}))
    assert checks(f.together())["wins"]["status"] == HOLDS
    f.future._held["drew"][3, 5] += 1
    assert checks(f.together())["wins"]["wrong"] == 1


def test_the_line_for_a_gap_is_drawn_for_all_the_games_at_once(app):
    """Chance alone gives one gap past it, among all the games, one time in a thousand."""
    from statistics import NormalDist

    found = checks(future(app, cutoff=CUTOFFS[0], draws=DRAWS).together())["games"]
    games = int(found["looked"].split(" games")[0])
    assert found["line"] == pytest.approx(NormalDist().inv_cdf(1 - 1 / (2_000 * games)))
    assert games > 10 and found["line"] > 3.5


@pytest.mark.skipif(not Path(".data/nba").exists(), reason="the NBA archive is not here")
def test_on_the_nba_season_with_its_play_in_everything_holds(tmp_path):
    """The archived 2025-26 season: a bracket with losers of the play-in sent on."""
    import os

    from statseye.engine.season import places

    if os.environ.get("STATSEYE_APP_CACHE"):
        places.keep(os.environ["STATSEYE_APP_CACHE"])
    place = places.archived(tmp_path / "year.sqlite", 2026, data=Path(".data/nba"),
                            plays=[Path(".data/realtime/plays")])  # fmt: skip
    told = future(Application([place]), cutoff="2026-01-15T17:00:00Z", draws=2_000, seed=42)
    found = checks(told.together())
    assert {k: c["status"] for k, c in found.items()} == {
        "wins": HOLDS, "places": HOLDS, "bracket": HOLDS, "games": HOLDS,
        "next": NOT_ASKED, "players": NOT_ASKED}  # fmt: skip
    assert found["games"]["looked"].startswith("628 games")


def test_the_ahead_page_ends_with_them(app, tmp_path):
    f = future(app, cutoff=NIGHT, draws=DRAWS)
    told = json.loads(json.dumps(f.together()))
    body = json.loads(json.dumps(f.to_dict(f.selection.date, 1)))
    shown = _page("await ahead();return JSON.stringify(SECTIONS);", body, tmp_path,
                  together=told)  # fmt: skip
    assert shown[-1] == "Held together"
    # Nothing is said of it where nothing was simulated.
    shown = _page("await ahead();return JSON.stringify(SECTIONS);", body, tmp_path)
    assert "Held together" not in shown
