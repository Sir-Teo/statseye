"""The European cups, told with what their clubs did at home."""

import json
import pickle
import zlib
from datetime import date, timedelta

import pytest

from statseye import any_sport
from tools import europe, leagues


def game(n, day, home, away, hs="", as_="", season=2026):
    return leagues.Game(f"{n}", f"{day}", f"{day}", season, home, away, hs, as_, 0)


def rounds(names, start, count, season=2026):
    """Games in which those named first score more."""
    out = []
    for n in range(count):
        a, b = names[n % len(names)], names[(n + 1 + n % (len(names) - 1)) % len(names)]
        i, j = names.index(a), names.index(b)
        out.append(
            game(
                f"{start}-{n}",
                start + timedelta(days=n),
                a,
                b,
                (j - i > 0) * 2 + n % 2,
                (i - j > 0) * 2 + n % 3 // 2,
                season,
            )
        )
    return out


def test_a_club_is_found_under_the_name_its_league_gives_it():
    told = europe.named(
        "ENG", {"Manchester City FC", "Manchester United FC", "Arsenal FC", "Luton Town FC"}
    )
    assert told == {
        "Manchester City FC": "Manchester City",
        "Manchester United FC": "Manchester United",
        "Arsenal FC": "Arsenal",
    }
    assert europe.named("ITA", {"FC Internazionale Milano", "AC Milan"}) == {
        "FC Internazionale Milano": "Inter Milan", "AC Milan": "AC Milan"}  # fmt: skip
    assert europe.named("FRA", {"Paris FC", "Paris Saint-Germain FC"}) == {
        "Paris Saint-Germain FC": "Paris Saint-Germain"
    }


def test_a_name_that_could_be_two_clubs_is_left_alone():
    assert europe.named("TUR", {"Galatasaray A", "Galatasaray B"}) == {}


def test_only_the_cups_have_games_to_come_and_no_other_club_is_taken_for_one_of_theirs():
    day = date(2026, 9, 1)
    cup = [game(1, day, "Arsenal", "Lille", 1, 0), game(2, date(2027, 1, 20), "Lille", "Arsenal")]
    home = [
        game(3, day, "Arsenal FC", "Luton Town FC", 3, 0),
        game(4, date(2027, 1, 9), "Luton Town FC", "Arsenal FC"),
    ]
    rows = europe.rows({"Champions League": cup}, {"ENG": home})
    assert [(r["competition"], r["home"], r["away"], r["home_league"], r["away_league"]) for r in rows] == [
        ("Champions League", "Arsenal", "Lille", "ENG", "FRA"), ("ENG", "Arsenal", "Luton Town FC (ENG)", "ENG", "ENG"),
        ("Champions League", "Lille", "Arsenal", "FRA", "ENG")]  # fmt: skip


def test_a_new_club_without_a_country_is_told_of():
    with pytest.raises(SystemExit, match="Nowhere FC"):
        europe.rows(
            {"Champions League": [game(1, date(2026, 9, 1), "Nowhere FC", "Lille", 1, 0)]}, {}
        )


def test_a_cup_learns_from_the_leagues_and_shows_only_its_own_games(tmp_path):
    clubs = ["Arsenal", "Lille", "Roma", "Porto"]
    cup = rounds(clubs, date(2026, 9, 1), 30) + [game("n", date(2027, 1, 9), "Porto", "Arsenal")]
    home = {"ENG": rounds(["Arsenal FC", "Chelsea FC", "Luton Town FC"], date(2026, 8, 1), 60)}
    some = leagues.save(tmp_path, {"ucl": (cup, 0)}, date(2027, 1, 2), home)
    assert "1 countr" in some[0]["note"]
    who = pickle.loads(zlib.decompress((tmp_path / "ucl-who.bin").read_bytes()))
    assert who.about == "Champions League" and len(who.past) == 90
    assert len(any_sport.games_of(who.past, who.about)) == 30
    assert [any_sport.names(c) for c, _ in who.ahead] == [("Porto", "Arsenal")]
    assert {s["name"] for s in who.sides} == set(clubs)
    assert "Luton" not in (tmp_path / "ucl.csv").read_text("utf-8")
    assert json.loads((tmp_path / "leagues.json").read_text("utf-8"))
