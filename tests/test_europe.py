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


def test_the_german_cup_learns_from_the_divisions(tmp_path):
    top, second, third = (
        ["Ash", "Beech", "Cedar"],
        ["Elm", "Fir", "Gorse"],
        ["Hazel", "Ivy", "Juniper"],
    )
    start = date(2026, 8, 1)
    got = {
        k: (rounds(names, start, 40), 0)
        for k, names in zip(("bl1", "bl2", "bl3"), (top, second, third), strict=True)
    }
    cup = rounds(["Ash", "Elm", "Hazel", "Larch"], date(2026, 9, 20), 20) + [
        game("n", date(2027, 2, 2), "Ash", "Larch")
    ]
    some = {x["id"]: x for x in leagues.save(tmp_path, got | {"dfb": (cup, 0)}, date(2027, 1, 2))}
    assert "first three divisions" in some["dfb"]["note"] and not some["dfb"]["table"]
    who = pickle.loads(zlib.decompress((tmp_path / "dfb-who.bin").read_bytes()))
    assert len(who.past) == 140 and {s["name"] for s in who.sides} == {
        "Ash",
        "Elm",
        "Hazel",
        "Larch",
    }
    ((contest, _),) = who.ahead
    assert "league:bl1" in contest.home and "league:below" in contest.away


def test_a_single_tie_that_went_to_extra_time_was_level():
    def match(id, ends):
        return {"matchID": id, "matchDateTime": "2026-09-01T20:00:00", "matchDateTimeUTC": "2026-09-01T18:00:00Z",
                "matchIsFinished": True, "team1": {"teamId": 1, "teamName": "Ash"}, "team2": {"teamId": 2, "teamName": "Elm"},
                "matchResults": [dict(resultTypeKind=k, resultOrderID=n, pointsTeam1=a, pointsTeam2=b) for n, (k, a, b) in enumerate(ends)]}  # fmt: skip

    told = {2026: [match(1, [("After90Minutes", 6, 7), ("AfterExtraTime", 2, 2), ("AfterPenalties", 6, 7)]),
                   match(2, [("After90Minutes", 2, 3), ("AfterExtraTime", 2, 3)]),
                   match(3, [("After90Minutes", 1, 1), ("AfterExtraTime", 2, 1)]), match(4, [("After90Minutes", 0, 3)])]}  # fmt: skip
    scores = {g.id: (g.home_score, g.away_score) for g in leagues.open_games(told, once=True)}
    assert scores == {"1": (2, 2), "2": (2, 2), "3": (1, 1), "4": (0, 3)}
    assert {g.id: g.home_score for g in leagues.open_games(told)}["2"] == 2 and leagues.open_games(
        told
    )[0].away_score == 7
    assert [g.after for g in leagues.open_games(told)] == ["", "", "home", ""]  # Only after a level game.


def test_an_ice_hockey_table_has_the_points_of_overtime(tmp_path):
    from statseye.gui import answer
    from statseye.gui.read import read

    sides = ["Ash", "Beech", "Cedar", "Elm"]
    pairs = [(a, b) for a in sides for b in sides if a != b] * 4
    some = [leagues.Game(f"g{n}", "", f"2026-{9 + n // 14:02}-{n % 14 * 2 + 1:02}", 2026, a, b, *(("", "") if n >= 42 else (n % 3, (n * 5) % 4)), 0, (),
                         "away" if n < 42 and n % 3 == (n * 5) % 4 else "") for n, (a, b) in enumerate(pairs)]
    assert any(g.after for g in some)
    text = leagues.written(some, True)
    rest = answer.rest(read(text.encode(), "DEL").rows)
    told = rest.end("3-2-1-0")
    assert sum(t["now"] for t in told["teams"]) == 3 * 42
    assert sum(t["mean"] for t in told["teams"]) == pytest.approx(3 * 48)
    assert sum(t["now"] for t in rest.end("3-1-0")["teams"]) == 3 * 42 - sum(bool(g.after) for g in some)
    with pytest.raises(SystemExit, match="after_level"):
        answer.rest(read(leagues.written(some).encode(), "DEL").rows).end("3-2-1-0")

def test_a_score_that_the_source_has_wrong_is_put_right_once():
    from tools.leagues import WRONG, Game, righted

    (day, home, away), (was, now) = next(iter(WRONG.items()))
    g = Game("1", "", day, 2024, home, away, *was, 0, ((1, 0),))
    assert righted(g)[6:] == (*now, 0, (), "")
    for other in (g._replace(home_score=7), g._replace(date="2024-10-03")):
        assert righted(other) == other


def test_two_sources_are_held_against_each_other_by_their_own_names():
    from tools.compare import paired
    from tools.leagues import Game

    sides, theirs = ["Ay", "Be", "Ce", "De"], {"Ay": "FC A", "Be": "B 04", "Ce": "C City", "De": "SV D"}
    rounds = [(0, 1, 2, 3), (2, 0, 3, 1), (0, 3, 1, 2), (1, 0, 3, 2), (0, 2, 1, 3), (3, 0, 2, 1)]
    ours = [Game("1", "", f"2026-01-0{d + 1}", 2025, sides[r[i]], sides[r[i + 1]], d, i, 0, ())
            for d, r in enumerate(rounds) for i in (0, 2)]  # fmt: skip
    other = [(g.date, theirs[g.home], theirs[g.away], (g.home_score, g.away_score)) for g in ours]
    other[3] = (*other[3][:3], (9, 9))
    pairs = paired(ours, other)
    assert len(pairs) == 12
    assert [g for g, s in pairs if (g.home_score, g.away_score) != s] == [ours[3]]
