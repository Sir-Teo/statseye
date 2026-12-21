"""The other leagues of the public soccer match archive: each declared apart, read from its own
file, and found beside the first without anybody naming it."""

import json
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from test_engine_season_yardstick import soccer_files

from statseye.engine.season import soccer, sources, yardstick
from statseye.engine.season.__main__ import _leagues, _soccer, main
from statseye.engine.season.competition import Team
from statseye.engine.season.places import soccer_league, soccer_leagues
from statseye.engine.season.soccer import BY_EACH_OTHER, BY_GOALS, COUNTRIES, LEAGUES, league
from statseye.engine.season.travel import Traveller, table

SOCCER = os.environ.get("STATSEYE_SOCCER_EVENTS")


def clubs(n):
    return [Team(str(100 + k), f"Club {k}") for k in range(n)]


def moved(tmp_path, country, odd=None):
    """The small archive of the tests, under the name of another league's file."""
    folder, matches = soccer_files(tmp_path / "files")
    (folder / "matches_England.json").rename(folder / LEAGUES[country].file)
    if odd:
        teams = json.loads((folder / "teams.json").read_text())
        teams[0]["name"] = odd
        (folder / "teams.json").write_text(json.dumps(teams))
    return folder, matches


def test_each_league_is_declared_apart_and_england_s_is_what_it_was():
    assert COUNTRIES == ("england", "spain", "germany", "italy", "france")
    assert league("england", 2018, clubs(20)).to_dict() == (
        soccer.premier_league(2018, clubs(20)).to_dict()
    )
    want = {"spain": ("la-liga", 20, 38, (18, 19, 20), "Europe/Madrid"),
            "germany": ("bundesliga", 18, 34, (17, 18), "Europe/Berlin"),
            "italy": ("serie-a", 20, 38, (18, 19, 20), "Europe/Rome"),
            "france": ("ligue-1", 20, 38, (19, 20), "Europe/Paris")}  # fmt: skip
    for country, (key, n, games, down, zone) in want.items():
        rules = league(country, 2018, clubs(n))
        assert (rules.key, len(rules.teams), rules.games, rules.zone) == (key, n, games, zone)
        assert rules.places == {"champion": (1,), "relegated": down}
        assert (rules.draws, rules.points, rules.sport) == (True, (3, 1, 0), "soccer")
        # Nobody read the league's own rules, and that is said with the rules themselves.
        assert "were not read" in rules.notes[0] and rules.sources == ()
        with pytest.raises(ValueError, match=f"{LEAGUES[country].name} has {n} clubs, not 19"):
            league(country, 2018, clubs(19))
    with pytest.raises(ValueError, match="no league of 'wales' is declared. Known: england, spain"):
        league("wales", 2018, clubs(20))


def test_what_orders_a_table_is_the_league_s_own_and_what_is_left_out_is_said():
    by = {c: LEAGUES[c].ranking for c in LEAGUES}
    assert by["germany"] is BY_GOALS and by["france"] is BY_GOALS
    assert by["spain"] is BY_EACH_OTHER and by["italy"] is BY_EACH_OTHER
    assert BY_GOALS.two == ("margin", "scored") and BY_GOALS.last[0] == "each_other"
    assert BY_EACH_OTHER.two == ("each_other", "margin", "scored") == BY_EACH_OTHER.many
    for country in ("spain", "italy"):
        notes = " ".join(LEAGUES[country].notes)
        assert "goal difference in the games between them" in notes and "not counted here" in notes
    for country in ("germany", "france"):
        assert "does not count as relegated" in " ".join(LEAGUES[country].notes)


def test_clubs_level_on_points_are_put_as_each_league_puts_them(tmp_path):
    # The same matches under two leagues' names. Three clubs end level on 59 points.
    folder, _ = moved(tmp_path, "spain")
    (folder / LEAGUES["france"].file).write_text((folder / LEAGUES["spain"].file).read_text())
    level = {}
    for country in ("spain", "france"):
        place = soccer_league(tmp_path / f"{country}.sqlite", folder, country)
        rows = table(place.read(place.end).season)
        level[country] = [r["team"] for r in rows if r["points"] == 59]
        assert [r["points"] for r in rows] == sorted((r["points"] for r in rows), reverse=True)
    # By the games between them first in one, and by their goals in all games in the other.
    assert level["spain"] == ["105", "111", "120"]
    assert level["france"] == ["120", "105", "111"]


def test_a_league_is_read_from_its_own_file_with_names_as_they_are_written(tmp_path):
    folder, matches = moved(tmp_path, "spain", odd="Atl\\u00e9tico Madrid")
    whole = soccer.archive(folder, country="spain")
    assert whole.competition.key == "la-liga" and len(whole.fixtures) == len(matches) == 380
    assert whole.competition.team("101").name == "Atlético Madrid"
    assert whole.origin["archive"] == "matches_Spain"
    with pytest.raises(FileNotFoundError, match="holds no matches_Italy.json"):
        soccer.archive(folder, country="italy")
    with pytest.raises(FileNotFoundError, match="holds no matches_England.json"):
        soccer.archive(folder)
    with pytest.raises(ValueError, match="no league of 'wales' is declared"):
        soccer.archive(folder, country="wales")
    place = soccer_league(tmp_path / "one.sqlite", folder, "spain")
    assert place.title == "The La Liga season of 2017–18" and place.key == ("soccer", "la-liga")
    season = place.read(place.end).season
    assert len(season.settled) == 380 and season.competition.places["top-four"] == (1, 2, 3, 4)
    assert len(table(season)) == 20
    # Asked for twice, it is opened once.
    (again,) = soccer_leagues(tmp_path / "more", folder, ["spain", "spain"])
    assert again.key == place.key
    # What yardstick is given to open it by in another process.
    opened = yardstick.opened(("soccer", str(folder), "spain"), tmp_path)
    assert opened.key == place.key


def test_two_leagues_are_two_seasons_gone_by(tmp_path):
    folder, _ = moved(tmp_path, "italy")
    (folder / LEAGUES["spain"].file).write_text((folder / LEAGUES["italy"].file).read_text())
    places = soccer_leagues(tmp_path / "into", folder, ["italy", "spain"])
    assert [p.key for p in places] == [("soccer", "serie-a"), ("soccer", "la-liga")]
    app = Traveller(places, warm=False)
    assert {k[:2] for k in app.whole} == {p.key for p in places}
    # Every league of the folder is looked at, and the ones that are not there are said.
    found = sources.gone(tmp_path / "found", data=tmp_path / "none", soccer=folder, tennis=None)
    assert [f.usable for f in found] == [False, True, False, True, False]
    assert found[0].why == f"{folder} holds no matches_England.json"
    assert found[1].title == "The La Liga season of 2017–18, from an archive"


def test_the_commands_take_the_leagues_that_are_asked_for(tmp_path, capsys):
    args = lambda **given: SimpleNamespace(**{"soccer": None, "league": None, **given})  # noqa: E731
    # England's is named as it always was, so what was kept of it is found again.
    assert _soccer(args(soccer="a")) == [("soccer", "a")]
    assert _soccer(args(soccer="a", league=["spain", "england", "spain"])) == [
        ("soccer", "a", "spain"),
        ("soccer", "a"),
    ]
    assert _leagues(args(league=["italy", "all"])) == list(COUNTRIES)
    assert _soccer(args()) == []
    for given, why in (
        (["replays", "--league", "spain", "--into", str(tmp_path / "r")],
         "--league goes with the soccer archive"),
        (["travel", "--sport", "soccer", "--league", "spain"], "--league goes with --soccer"),
        (["predict", "--sport", "soccer", "--league", "spain", "--list"],
         "--league goes with --past-soccer"),
        (["reach", "--soccer", str(tmp_path), "--league", "all", "--from", str(tmp_path),
          "--into", str(tmp_path / "x")], "one league at a time"),
    ):  # fmt: skip
        assert main(given) == 2, given
        assert why in capsys.readouterr().err, given
    with pytest.raises(SystemExit):
        main(["travel", "--soccer", str(tmp_path), "--league", "wales"])


@pytest.mark.skipif(not SOCCER, reason="needs the public soccer match archive")
def test_the_five_leagues_of_the_archive_end_as_they_did(tmp_path):
    ends = {
        "premier-league": (380, ["Manchester City", "Manchester United", "Tottenham Hotspur"],
                           ["Swansea City", "Stoke City", "West Bromwich Albion"], 100),
        "la-liga": (380, ["Barcelona", "Atlético Madrid", "Real Madrid"],
                    ["Deportivo La Coruña", "Las Palmas", "Málaga"], 93),
        "bundesliga": (306, ["Bayern München", "Schalke 04", "Hoffenheim"],
                       ["Wolfsburg", "Hamburger SV", "Köln"], 84),
        "serie-a": (380, ["Juventus", "Napoli", "Roma"],
                    ["Crotone", "Hellas Verona", "Benevento"], 95),
        "ligue-1": (380, ["PSG", "Monaco", "Olympique Lyonnais"], ["Toulouse", "Troyes", "Metz"],
                    93),
    }  # fmt: skip
    places = soccer_leagues(tmp_path, SOCCER)
    assert [p.key[1] for p in places] == list(ends)
    for place in places:
        games, top, bottom, points = ends[place.key[1]]
        season = place.read(place.end).season
        rows = table(season)
        named = [place.names.get(r["team"], r["team"]) for r in rows]
        assert len(season.settled) == games and rows[0]["points"] == points
        assert (named[:3], named[-3:]) == (top, bottom), place.title
        # Who went down, by the places the league is declared with.
        down = season.competition.places["relegated"]
        assert [named[k - 1] for k in down] == bottom[-len(down) :]
